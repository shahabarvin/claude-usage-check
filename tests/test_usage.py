"""Tests for scripts/usage.py. Run: python3 -m unittest discover -s tests -v"""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("usage", os.path.join(ROOT, "scripts", "usage.py"))
usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usage)

NOW = time.time()


def cc_cache(account="acct-1", fetched=NOW, limits=True):
    """A ~/.claude.json with Claude Code's usage cache, shaped like the real one."""
    iso = lambda ts: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(ts))
    util = {"five_hour": {"utilization": 4, "utilization_precise": 3.2, "resets_at": iso(NOW + 3600)},
            "seven_day": {"utilization": 8, "utilization_precise": 7.4, "resets_at": iso(NOW + 86400)},
            "seven_day_opus": None, "extra_usage": {"is_enabled": False, "utilization": None}}
    if limits:
        util["limits"] = [
            {"kind": "session", "percent": 4, "percent_precise": 3.2, "resets_at": iso(NOW + 3600), "severity": "normal"},
            {"kind": "weekly_all", "percent": 8, "percent_precise": 7.4, "resets_at": iso(NOW + 86400), "severity": "normal"},
            {"kind": "weekly_scoped", "percent": 0, "percent_precise": 0, "resets_at": iso(NOW + 86400),
             "scope_key": "fable", "severity": "normal"},
            {"kind": "team_weekly", "percent": 21, "percent_precise": None, "resets_at": iso(NOW + 86400), "severity": "warning"},
        ]
    return {"oauthAccount": {"accountUuid": "acct-1"},
            "cachedUsageUtilization": {"fetchedAtMs": fetched * 1000, "accountUuid": account, "utilization": util}}


class TempConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmp
        self.real_paid_check = usage.paid_check
        self.paid_calls = 0

    def tearDown(self):
        usage.paid_check = self.real_paid_check
        if self.saved is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, obj):
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)

    def fake_paid(self, pct=50.0):
        def paid():
            self.paid_calls += 1
            return {"five_hour": (pct, NOW + 3600), "seven_day": (20.0, NOW + 86400)}, {"status": "allowed"}
        usage.paid_check = paid

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = usage.main(list(args))
        return code, out.getvalue()


class Sources(TempConfig):
    def test_claude_code_cache_limits(self):
        r = {x["name"]: x for x in usage.from_claude_code(cc_cache(), "acct-1")}
        self.assertEqual(set(r), {"five_hour", "seven_day", "seven_day_fable", "team_weekly"})
        self.assertEqual(r["five_hour"]["pct"], 3.2)  # the precise value wins
        self.assertEqual(r["team_weekly"]["pct"], 21.0)  # falls back to the rounded one
        self.assertEqual(r["team_weekly"]["severity"], "warning")
        self.assertAlmostEqual(r["seven_day"]["t"], NOW, places=0)
        self.assertAlmostEqual(r["five_hour"]["resets_at"], NOW + 3600, delta=1)

    def test_claude_code_cache_of_another_account_is_ignored(self):
        self.assertEqual(usage.from_claude_code(cc_cache(account="someone-else"), "acct-1"), [])

    def test_claude_code_cache_without_limits_list(self):
        r = {x["name"]: x["pct"] for x in usage.from_claude_code(cc_cache(limits=False), "acct-1")}
        self.assertEqual(r, {"five_hour": 3.2, "seven_day": 7.4})

    def test_guard_caches(self):
        self.write("plugins/data/usage-check-skills-dir/usage.json", {"windows": {
            "five_hour": {"pct": 91.0, "resets_at": NOW + 600, "t": NOW - 60, "src": "headless"}}})
        self.write("plugins/data/usage-guard-x/usage.json", {"windows": {
            "seven_day": {"pct": 40.0, "resets_at": NOW + 86400, "t": NOW - 60, "src": "api"}}})
        sources = sorted(r["source"] for r in usage.from_guard())
        self.assertEqual(sources, ["automatic guard (headless)", "usage-guard (api)"])

    def test_guard_active_only_when_its_hooks_ran_lately(self):
        self.assertFalse(usage.guard_active(NOW))
        self.write("plugins/data/usage-check-skills-dir/sessions/s1.json", {"t": NOW})
        self.assertTrue(usage.guard_active(time.time()))
        self.assertFalse(usage.guard_active(time.time() + 2 * 86400))  # a leftover folder doesn't count

    def test_merge_keeps_freshest_and_drops_reset_windows(self):
        old = usage.reading("five_hour", 10, NOW + 3600, NOW - 900, "a")
        new = usage.reading("five_hour", 12, NOW + 3600, NOW - 60, "b")
        gone = usage.reading("seven_day", 99, NOW - 1, NOW - 60, "c")
        best = usage.merge([old, new, gone], NOW)
        self.assertEqual(best["five_hour"]["source"], "b")
        self.assertNotIn("seven_day", best)

    def test_parse_events(self):
        event = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": {
            "five_hour": {"utilization": 0.04, "resetsAt": 1797897000},
            "seven_day_opus": {"utilization": 0.7, "resetsAt": 1798351200},
            "seven_day_oauth_apps": {"utilization": 0.9, "resetsAt": 1798351200}}}}
        w, info = usage.parse_events("noise\n" + json.dumps(event) + "\n{}")
        self.assertEqual(set(w), {"five_hour", "seven_day_opus"})  # a 0-1 fraction becomes a percent
        self.assertAlmostEqual(w["five_hour"][0], 4.0)
        self.assertEqual(info["status"], "allowed")
        legacy = json.dumps({"type": "rate_limit_event", "rate_limit_info": {
            "rateLimitType": "seven_day", "utilization": 0.5, "resetsAt": 1798351200}})
        self.assertAlmostEqual(usage.parse_events(legacy)[0]["seven_day"][0], 50.0)


class Cost(TempConfig):
    def test_cached_never_pays(self):
        self.fake_paid()
        code, out = self.run_main("--cached")
        self.assertEqual(self.paid_calls, 0)
        self.assertEqual(code, 1)
        self.assertIn("No reading available", out)

    def test_fresh_free_reading_means_no_paid_check(self):
        self.fake_paid()
        self.write(".claude.json", cc_cache(fetched=NOW - 60))
        code, out = self.run_main()
        self.assertEqual((code, self.paid_calls), (0, 0))
        self.assertIn("cost: none", out)
        self.assertIn("Fable weekly", out)
        self.assertIn("only Fable models count", out)

    def test_stale_readings_pay_once_then_reuse(self):
        self.fake_paid(pct=55.0)
        self.write(".claude.json", cc_cache(fetched=NOW - 3600))
        code, out = self.run_main()
        self.assertEqual(self.paid_calls, 1)
        self.assertIn("one paid check", out)
        self.assertIn("55.0%", out)
        code, out = self.run_main()  # the paid result is now the freshest free reading
        self.assertEqual(self.paid_calls, 1)
        self.assertIn("last paid check", out)

    def test_max_age_and_fresh(self):
        self.fake_paid()
        self.write(".claude.json", cc_cache(fetched=NOW - 600))
        self.run_main("--max-age", "30")
        self.assertEqual(self.paid_calls, 0)
        self.run_main("--max-age", "5")
        self.assertEqual(self.paid_calls, 1)
        self.run_main("--fresh")
        self.assertEqual(self.paid_calls, 2)

    def test_failed_paid_check_shows_older_readings(self):
        usage.paid_check = lambda: (None, "no Claude Code binary found")
        self.write(".claude.json", cc_cache(fetched=NOW - 3600))
        code, out = self.run_main("--json")
        d = json.loads(out)
        self.assertEqual(code, 0)
        self.assertFalse(d["paid_check"])
        self.assertIn("binary", d["error"])
        self.assertEqual({w["name"] for w in d["windows"]} >= {"five_hour", "seven_day"}, True)


class Pace(unittest.TestCase):
    def test_eta_only_when_high_and_rising(self):
        hist = [{"name": "five_hour", "pct": 60.0, "t": NOW - 1200, "resets_at": NOW + 7200},
                {"name": "five_hour", "pct": 80.0, "t": NOW, "resets_at": NOW + 7200}]
        r = usage.reading("five_hour", 80.0, NOW + 7200, NOW, "x")
        self.assertAlmostEqual(usage.eta_minutes(hist, r, NOW), 20.0)  # 1%/min, 20 points left
        low = usage.reading("five_hour", 30.0, NOW + 7200, NOW, "x")
        self.assertIsNone(usage.eta_minutes(hist, low, NOW))


if __name__ == "__main__":
    unittest.main()
