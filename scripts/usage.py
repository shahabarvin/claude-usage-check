#!/usr/bin/env python3
"""Claude plan usage (5-hour, weekly, per-model and team limits) at the lowest cost.

Free sources first: local files that Claude Code or usage-guard already keep.
  1. Claude Code's own cache in ~/.claude.json (cachedUsageUtilization), when it
     belongs to the account that is logged in now.
  2. The automatic guard's cache: this plugin's hooks (plugins/data/usage-check*), or
     the separate usage-guard plugin (plugins/data/usage-guard*).
  3. This script's own cache of its last paid check.
Only when every free reading of the 5-hour and weekly limits is older than the
allowed age does it pay for one tiny headless `claude -p` call (about 2,000 Haiku
input tokens) whose output carries the limits. It never reads credentials and never
calls a usage endpoint itself.

  usage.py              best reading; one paid check only if all are older than 15 min
  usage.py --max-age N  the same with N minutes
  usage.py --cached     never pay: show what the free sources have, with their age
  usage.py --fresh      always make the paid check
  usage.py --json       machine-readable output

Standard library only (Python 3.8+). Exit code 1 when no reading is available.
"""

import glob
import json
import os
import subprocess
import sys
import tempfile
import time

DEFAULT_MAX_AGE_MIN = 15
MAIN_WINDOWS = ("five_hour", "seven_day")
HISTORY_MAX = 300

# The paid check. A one-line system prompt, no tools, MCP servers or skills keep it at
# about 2,000 input tokens; hooks off and no transcript keep it invisible. If an older
# Claude Code rejects one of these flags, the plain call runs once instead.
SLIM_ARGS = ["-p", "reply with just: ok", "--model", "haiku", "--effort", "low",
             "--output-format", "stream-json", "--verbose",
             "--system-prompt", "Reply with ok.", "--tools", "", "--strict-mcp-config",
             "--disable-slash-commands", "--no-session-persistence",
             "--settings", '{"disableAllHooks":true}']
PLAIN_ARGS = ["-p", "reply with just: ok", "--model", "haiku", "--output-format", "stream-json", "--verbose"]
# Windows: start claude without a console window.
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}

# Claude Code's limit kinds, named the way the rest of the tooling names windows.
KIND_NAMES = {"session": "five_hour", "weekly_all": "seven_day",
              "team_daily": "team_daily", "team_weekly": "team_weekly"}
IGNORED = {"extra_usage", "seven_day_oauth_apps"}


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def claude_json_path():
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return os.path.join(os.environ["CLAUDE_CONFIG_DIR"], ".claude.json")
    return os.path.join(os.path.expanduser("~"), ".claude.json")


def own_dir():
    d = os.path.join(config_dir(), "usage-check")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json(path, obj):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, separators=(",", ":"))
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def parse_ts(value):
    """Epoch seconds from epoch s/ms numbers or ISO-8601 strings."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) / 1000.0 if value > 1e12 else float(value)
    try:
        from datetime import datetime

        s = str(value).strip().replace("Z", "+00:00")
        if "." in s:  # older Pythons reject sub-second precision with a time zone
            head, _, tail = s.partition(".")
            tz = ""
            for sep in ("+", "-"):
                if sep in tail:
                    tz = sep + tail.split(sep, 1)[1]
                    break
            s = head + tz
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return None


def reading(name, pct, resets_at, t, source, severity=None):
    return {"name": name, "pct": float(pct), "resets_at": resets_at, "t": float(t),
            "source": source, "severity": severity}


# --------------------------------------------------------------------------- #
# Free sources
# --------------------------------------------------------------------------- #

def from_claude_code(cj, account):
    """Readings from Claude Code's cache in ~/.claude.json; [] if absent or another account's."""
    c = (cj or {}).get("cachedUsageUtilization")
    if not isinstance(c, dict) or not isinstance(c.get("fetchedAtMs"), (int, float)):
        return []
    if account and c.get("accountUuid") and c["accountUuid"] != account:
        return []
    t = c["fetchedAtMs"] / 1000.0
    u = c.get("utilization") or {}
    out = []
    limits = u.get("limits")
    if isinstance(limits, list) and limits:
        for lim in limits:
            if not isinstance(lim, dict):
                continue
            pct = lim.get("percent_precise")
            if not isinstance(pct, (int, float)):
                pct = lim.get("percent")
            if not isinstance(pct, (int, float)):
                continue
            kind = lim.get("kind")
            if kind == "weekly_scoped":
                name = "seven_day_" + str(lim.get("scope_key") or "scoped")
            else:
                name = KIND_NAMES.get(kind, str(kind))
            out.append(reading(name, pct, parse_ts(lim.get("resets_at")), t, "Claude Code cache", lim.get("severity")))
        return out
    for name, w in u.items():
        if name in IGNORED or not isinstance(w, dict):
            continue
        pct = w.get("utilization_precise")
        if not isinstance(pct, (int, float)):
            pct = w.get("utilization")
        if isinstance(pct, (int, float)):
            out.append(reading(name, pct, parse_ts(w.get("resets_at")), t, "Claude Code cache"))
    return out


# Data folders of the automatic guard: this plugin's hooks, or the separate usage-guard plugin.
GUARD_DIRS = (("usage-check*", "automatic guard"), ("usage-guard*", "usage-guard"))


def from_guard():
    out = []
    for pattern, who in GUARD_DIRS:
        for path in glob.glob(os.path.join(config_dir(), "plugins", "data", pattern, "usage.json")):
            state = read_json(path)
            if not isinstance(state, dict):
                continue
            for name, w in (state.get("windows") or {}).items():
                if isinstance(w, dict) and isinstance(w.get("pct"), (int, float)) and w.get("t"):
                    out.append(reading(name, w["pct"], w.get("resets_at"), w["t"], "%s (%s)" % (who, w.get("src") or "?")))
    return out


def guard_active(now=None):
    """True when the automatic guard's hooks ran in the last day: they write session state on
    every prompt and tool call, so an uninstalled guard's leftover folder doesn't count."""
    now = now or time.time()
    for pattern, _ in GUARD_DIRS:
        for d in glob.glob(os.path.join(config_dir(), "plugins", "data", pattern, "sessions")):
            try:
                if any(now - os.path.getmtime(os.path.join(d, f)) < 86400 for f in os.listdir(d)):
                    return True
            except OSError:
                continue
    return False


def from_own_cache(account):
    s = read_json(os.path.join(own_dir(), "last.json"))
    if not isinstance(s, dict) or not s.get("t"):
        return []
    if account and s.get("account") and s["account"] != account:
        return []
    return [reading(n, w[0], w[1], s["t"], "last paid check") for n, w in (s.get("windows") or {}).items()
            if isinstance(w, list) and len(w) == 2 and isinstance(w[0], (int, float))]


def merge(readings, now):
    """The freshest reading per window, leaving out windows that have reset since."""
    best = {}
    for r in readings:
        if r["resets_at"] and r["resets_at"] <= now:
            continue
        if r["name"] not in best or r["t"] > best[r["name"]]["t"]:
            best[r["name"]] = r
    return best


def is_stale(best, now, max_age_s):
    main = [best[n] for n in MAIN_WINDOWS if n in best]
    return not main or any(now - r["t"] > max_age_s for r in main)


# --------------------------------------------------------------------------- #
# The paid check
# --------------------------------------------------------------------------- #

def claude_binary():
    """CLAUDE_CODE_EXECPATH (the running session's binary; it can also be node, hence
    --version), then the newest VS Code extension binary, claude on PATH, ~/.local/bin."""
    import shutil

    exe = "claude.exe" if os.name == "nt" else "claude"
    ext = sorted(glob.glob(os.path.join(os.path.expanduser("~"), ".vscode", "extensions",
                                        "anthropic.claude-code-*", "resources", "native-binary", exe)),
                 key=lambda p: os.path.getmtime(p), reverse=True)
    tried = set()
    for path in [os.environ.get("CLAUDE_CODE_EXECPATH")] + ext[:1] + [
            shutil.which("claude"), os.path.join(os.path.expanduser("~"), ".local", "bin", exe)]:
        if not path or path in tried or not os.path.isfile(path):
            continue
        tried.add(path)
        try:
            p = subprocess.run([path, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=20, encoding="utf-8", errors="replace", **NO_WINDOW)
            if "Claude Code" in (p.stdout or ""):
                return path
        except Exception:
            continue
    return None


def parse_events(text):
    """({window: (pct, resets_at)}, last rate_limit_info) from stream-json output, where
    utilization is a 0-1 fraction. Older versions send one window per event."""
    windows, last = {}, None
    for line in (text or "").splitlines():
        if '"rate_limit_event"' not in line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        info = ev.get("rate_limit_info") if isinstance(ev, dict) and ev.get("type") == "rate_limit_event" else None
        if not isinstance(info, dict):
            continue
        last = info
        unified = info.get("unifiedWindows")
        items = unified.items() if isinstance(unified, dict) else [(info.get("rateLimitType"), info)]
        for name, w in items:
            if name and name not in IGNORED and isinstance(w, dict) and isinstance(w.get("utilization"), (int, float)):
                windows[name] = (float(w["utilization"]) * 100.0, parse_ts(w.get("resetsAt")))
    return windows, last


def diagnose(out, err):
    source = result = None
    for line in (out or "").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            source = ev.get("apiKeySource")
        elif ev.get("type") == "result":
            result = ev.get("result")
    names = [k for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                         "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")
             if os.environ.get(k)]
    return "no limits in Claude Code's output (api key source: %s; result: %s; stderr: %s; auth env vars set: %s)" % (
        source or "n/a", (str(result) or "none")[:150], " ".join((err or "").split())[:200] or "none",
        ", ".join(names) or "none")


def paid_check():
    """One headless call. Returns ({window: (pct, resets_at)}, info) or (None, error)."""
    exe = claude_binary()
    if not exe:
        return None, "no Claude Code binary found (CLAUDE_CODE_EXECPATH, VS Code extension, PATH, ~/.local/bin)"
    env = dict(os.environ, USAGE_GUARD_DISABLE="1")
    error = None
    for args in (SLIM_ARGS, PLAIN_ARGS):
        try:
            p = subprocess.run([exe] + args, cwd=tempfile.gettempdir(), env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
                               encoding="utf-8", errors="replace", **NO_WINDOW)
        except Exception as e:
            error = "the check failed to run: %s" % type(e).__name__
            continue
        windows, info = parse_events(p.stdout)
        if windows:
            return windows, info or {}
        error = diagnose(p.stdout, p.stderr)
    return None, error


# --------------------------------------------------------------------------- #
# History and burn rate
# --------------------------------------------------------------------------- #

def record_history(best, now):
    path = os.path.join(own_dir(), "history.json")
    hist = read_json(path)
    if not isinstance(hist, list):
        hist = []
    seen = {(h.get("name"), round(h.get("t", 0))) for h in hist if isinstance(h, dict)}
    for r in best.values():
        if (r["name"], round(r["t"])) not in seen:
            hist.append({"name": r["name"], "pct": r["pct"], "t": r["t"], "resets_at": r["resets_at"]})
    hist = [h for h in hist if isinstance(h, dict) and now - h.get("t", 0) < 7 * 86400][-HISTORY_MAX:]
    write_json(path, hist)
    return hist


def eta_minutes(hist, r, now):
    """Minutes to 100% at the pace of the last 90 minutes, or None if it can't be told.
    Below 50% the pace is too noisy (sources differ in precision) to be worth showing."""
    if r["pct"] < 50:
        return None
    pts = sorted((h for h in hist if h.get("name") == r["name"] and now - h["t"] <= 5400
                  and (not r["resets_at"] or not h.get("resets_at") or abs(h["resets_at"] - r["resets_at"]) < 900)),
                 key=lambda h: h["t"])
    if len(pts) < 2 or pts[-1]["t"] - pts[0]["t"] < 600:
        return None
    rate = (pts[-1]["pct"] - pts[0]["pct"]) / ((pts[-1]["t"] - pts[0]["t"]) / 60.0)
    if rate <= 0.005:
        return None
    return max(0.0, (100.0 - r["pct"]) / rate)


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #

def label(name):
    if name == "five_hour":
        return "5-hour"
    if name == "seven_day":
        return "weekly"
    if name.startswith("seven_day_"):
        return "%s weekly" % name[len("seven_day_"):].capitalize()
    return name.replace("_", " ")


def scope(name):
    """The model family a model-scoped weekly limit counts, e.g. 'Fable' for seven_day_fable."""
    return name[len("seven_day_"):].capitalize() if name.startswith("seven_day_") else None


def fmt_age(seconds):
    m = int(seconds // 60)
    if m < 1:
        return "just now"
    if m < 60:
        return "%d min old" % m
    return "%dh%02d old" % divmod(m, 60)


def fmt_dur(minutes):
    m = int(round(minutes))
    if m < 60:
        return "%dm" % m
    h, m = divmod(m, 60)
    return "%dh%02dm" % (h, m) if h < 48 else "%dd%dh" % divmod(h, 24)


def main(argv):
    as_json = "--json" in argv
    cached_only = "--cached" in argv
    fresh = "--fresh" in argv
    max_age_min = DEFAULT_MAX_AGE_MIN
    if "--max-age" in argv:
        try:
            max_age_min = float(argv[argv.index("--max-age") + 1])
        except (IndexError, ValueError):
            print("usage: usage.py [--max-age MINUTES | --cached | --fresh] [--json]")
            return 2

    now = time.time()
    cj = read_json(claude_json_path()) or {}
    account = (cj.get("oauthAccount") or {}).get("accountUuid")
    best = merge(from_claude_code(cj, account) + from_guard() + from_own_cache(account), now)

    paid, error = False, None
    if fresh or (not cached_only and is_stale(best, now, max_age_min * 60)):
        windows, info = paid_check()
        if windows:
            paid = True
            write_json(os.path.join(own_dir(), "last.json"), {
                "t": now, "account": account, "status": info.get("status"),
                "windows": {n: [p, r] for n, (p, r) in windows.items()}})
            for n, (p, r) in windows.items():
                best[n] = reading(n, p, r, now, "paid check")
        else:
            error = info

    hist = record_history(best, now)
    rows = []
    for name in sorted(best, key=lambda n: (n not in MAIN_WINDOWS, MAIN_WINDOWS.index(n) if n in MAIN_WINDOWS else 0, n)):
        r = best[name]
        eta = eta_minutes(hist, r, now)
        ttr = (r["resets_at"] - now) / 60.0 if r["resets_at"] else None
        rows.append(dict(r, label=label(name), age_s=round(now - r["t"]),
                         eta_min=round(eta) if eta is not None and (ttr is None or eta < ttr) else None))

    if as_json:
        print(json.dumps({"windows": rows, "paid_check": paid, "error": error,
                          "guard_active": guard_active(now)}))
        return 0 if rows else 1
    if not rows:
        print("No reading available." + (" " + error if error else " Run without --cached for one paid check."))
        return 1
    for r in rows:
        line = "%-14s %5.1f%% used" % (r["label"], r["pct"])
        if scope(r["name"]):
            line += " (only %s models count)" % scope(r["name"])
        if r["resets_at"]:
            line += ", resets %s" % time.strftime("%a %H:%M %Z", time.localtime(r["resets_at"]))
        if r["eta_min"] is not None:
            line += ", ~%s to the limit at the recent pace" % fmt_dur(r["eta_min"])
        if r.get("severity") and r["severity"] != "normal":
            line += " (Claude Code: %s)" % r["severity"]
        line += "   [%s, %s]" % (r["source"], fmt_age(r["age_s"]))
        print(line)
    print("cost: %s" % ("one paid check, about 2,000 Haiku input tokens" if paid else "none (local readings)"))
    if error:
        print("note: the paid check failed, so older readings are shown: %s" % error)
    if guard_active(now):
        print("automatic guard: active (it warns Claude at 75%, 95% and 98% by default and keeps these readings fresh).")
    else:
        print("automatic guard: not active in this setup (check at checkpoints yourself).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
