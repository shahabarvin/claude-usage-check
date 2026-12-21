---
name: usage-check
description: Check the Claude plan usage (5-hour, weekly, per-model and team limits, reset times) at the lowest token cost, and work within a usage budget. Use when the user asks how much usage is left, sets a usage budget ("keep working until 90%"), asks Claude to stop, wait or write a hand-off before the limit runs out, or asks for usage checks at a frequency ("check every 10 minutes").
---

# Usage check

`scripts/usage.py` answers from free local readings when they are recent enough, and pays for one tiny check only when they are not. It never reads credentials and never calls a usage endpoint itself.

This folder is also a plugin with an automatic guard: hooks that warn Claude at 75%, 95% and 98% and make it hand off near the limit, with no request from anyone. Claude Code loads it when the folder sits in `~/.claude/skills/`; the output of `usage.py` says whether the guard is active.

## Run it

    python3 "<skill-dir>/scripts/usage.py"

On Windows use `python` instead of `python3`. `<skill-dir>` is the folder this SKILL.md is in.

| Flag | Cost | When |
| --- | --- | --- |
| none | free if a reading is under 15 minutes old, otherwise one paid check | the user asks how much is left |
| `--max-age N` | free if a reading is under N minutes old | checks at a frequency, and the pacing below |
| `--cached` | always free | an older number is good enough |
| `--fresh` | one paid check | the user wants an exact, current number |
| `--json` | as above | you need to parse the result |

A paid check is one headless `claude -p` call on Haiku: about 2,000 input tokens. It writes no transcript and runs no hooks.

The free sources, freshest wins:

1. Claude Code's own cache in `~/.claude.json`. It also has the per-model and team limits, but Claude Code refreshes it only now and then (for example at sign-in), so it is often old.
2. The automatic guard's cache. While the guard is active it stays fresh as Claude works.
3. The last paid check of this script.

Every line ends with its source and age. When you report a number that is more than a few minutes old, say how old it is.

Output:

    5-hour          15.0% used, resets Mon 18:50 EST   [automatic guard (headless), 3 min old]
    weekly           9.0% used, resets Sun 01:00 EST   [automatic guard (headless), 3 min old]
    Fable weekly     0.0% used (only Fable models count), resets Sun 01:00 EST   [Claude Code cache, 1h18 old]
    team weekly     21.0% used, resets Wed 17:11 EST   [Claude Code cache, 1h18 old]
    cost: none (local readings)
    automatic guard: active (it warns Claude at 75%, 95% and 98% by default and keeps these readings fresh).

- `5-hour` is the session limit and `weekly` the weekly limit. A model-scoped weekly limit counts only that model, so switching models escapes it. Team limits apply to the whole team plan.
- `~Xm to the limit at the recent pace` appears from 50% while usage is rising.
- Times are in the machine's time zone. A cloud machine usually runs on UTC.

Without Python, `sh "<skill-dir>/scripts/check-usage.sh"` (macOS, Linux, cloud) or `pwsh -NoProfile -File "<skill-dir>/scripts/check-usage.ps1"` (Windows) give the 5-hour and weekly limits. They always make the paid check.

## Budgets, waiting and hand-offs

When the user asks you to stop, wait or hand off before the limit, or sets a budget:

1. Check once now (no flag). If usage is already at or past the limit, say so and don't start.
2. The threshold is the user's number; without one, 90%.
3. If the output says the automatic guard is active, it already warns you (at 75%, 95% and 98% by default) and keeps its readings fresh. Don't duplicate it: check yourself only when the user's threshold is below the guard's, and then with `--cached`, which is free.
4. Otherwise check at natural checkpoints, after each finished unit of work and before anything large, paced by the distance to the threshold:
   - more than 30 points below it: `--max-age 30`
   - 10 to 30 points below: `--max-age 10`
   - closer: `--max-age 3`

   If the user asked for a frequency ("every 10 minutes"), use it as `--max-age`. Never check after every tool call.
5. At the threshold:
   - **Hand off.** Leave the code consistent (finish or revert the half-done edit). Write `HANDOFF.md` at the repo root for a reader with no context: goal; done, with commits; in progress, with exact files; next steps in order; decisions and gotchas; how to verify. Commit it only if the repo tracks such notes: if `HANDOFF.md` is gitignored, leave it uncommitted. Tell the user in three lines: the limit, the reset time, where the hand-off is. The user can also run `/usage-check:handoff` for the same protocol.
   - **Wait.** Start nothing new, tell the user the reset time, and end the turn. You can't sleep until the reset; the user or a scheduled task resumes the work.
6. When a message from the guard (`[usage-check] ...`) arrives, follow it: it wins over your own pacing.
7. If a check fails, say so. Don't assume there is budget left.

## Safety

The script reads only local files: from `~/.claude.json` only the usage cache and the current account id (a cache of another account is ignored), the guard's cache, and its own files in `~/.claude/usage-check/`. The paid check runs the user's own Claude Code binary. Never read `.credentials.json`, the Keychain or `CLAUDE_CODE_OAUTH_TOKEN`, and never call usage endpoints yourself. The guard reads the token only if the user turns `api_fallback` on.

## In a Claude Code cloud session

A cloud session starts without the user's personal skills. When the user gives you the link to this repository, clone it and run it:

    git clone https://github.com/shahabarvin/claude-usage-check ~/.claude/skills/usage-check
    python3 ~/.claude/skills/usage-check/scripts/usage.py

A fresh cloud machine has no free reading yet, so the first check there is paid. The guard starts with the next session on that machine.

## If no reading comes back

The paid check says why: the API key source (`none` is normal for a claude.ai login; anything else means an API key, which has no plan limits), the result text, stderr, and the names of the auth environment variables that are set. Show those to the user as they are.

- Claude Code 2.0.62 does not report limits; 2.1.306 and 2.1.333 do.
- By hand: run `claude -p "reply with just: ok" --model haiku --output-format stream-json --verbose` from a temporary directory and read the line with `"type":"rate_limit_event"`. There, `unifiedWindows.<window>.utilization` is a 0-1 fraction and `resetsAt` is in epoch seconds.
