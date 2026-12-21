---
name: usage-check
description: Check the current Claude plan usage (weekly limit percent used and reset time) from inside a session. Use when the user asks how much usage is left, or gives a usage budget for a task such as "keep working until usage reaches 98%".
---

# Usage check

You cannot run `/usage` yourself, but a headless Claude Code call reports the plan usage in its stream output. The bundled script makes one tiny Haiku call and prints the result.

## Run it

Windows:

    pwsh -NoProfile -File "<skill-dir>/scripts/check-usage.ps1"

macOS, Linux and Claude Code cloud sessions:

    sh "<skill-dir>/scripts/check-usage.sh"

`<skill-dir>` is the folder this SKILL.md is in.

Output:

    status: allowed_warning
    seven_day: 87% used, resets 2026-11-18 04:00 (local)

- `seven_day` is the weekly limit, `five_hour` is the session limit. Model-specific weekly limits, such as `seven_day_opus` or `seven_day_sonnet`, appear when the plan has them.
- Usually only the weekly window is returned. A missing `five_hour` line is normal, so say that you could not read it instead of guessing.
- `status` is `allowed`, `allowed_warning` (past 75%), or a rejected state when the limit is hit.
- The reset time is in the machine's time zone. The shell script prints the zone name after it, for example `UTC`.

## In a Claude Code cloud session

A cloud session runs on a fresh Linux machine, so the user's personal skills are not there. When the user gives you the link to this repository, clone it and run the script:

    git clone https://github.com/shahabarvin/claude-usage-check ~/.claude/skills/usage-check
    sh ~/.claude/skills/usage-check/scripts/check-usage.sh

- A cloud machine's clock is usually UTC. Give the reset time in the user's time zone if you know it, otherwise say that it is UTC.
- If no usage comes back, show the user the lines the script printed, unchanged. They say why.

## Working under a usage budget

When the user sets a limit such as "continue until 98%":

1. Check once before starting. If usage is already at or over the limit, stop and say so.
2. Check again at natural checkpoints: after each finished unit of work, and before starting anything large. Check more often as usage gets close to the limit, because one long step can add several percent.
3. Each check costs one small Haiku message (about 2,000 input tokens), so do not check after every tool call.
4. When usage reaches the limit, stop at the next safe point: leave the work in a consistent state, then report what is done, what is left, the current percent, and the reset time.
5. If a check fails or returns no data, tell the user. Do not assume there is budget left.

## If the script fails

When no usage comes back, the shell script prints `No rate limit data returned.` and one line for each binary it tried: its version, the API key source, the result text and the start of stderr. It then lists which auth environment variables are set (names only, never values) and whether `~/.claude/.credentials.json` exists.

- `api key source: none` is normal for a claude.ai login. Together with a login error in `result`, it means that binary is not logged in. Any other source means an API key is in use, and plan usage exists only for a claude.ai subscription login.
- `result: ok` without usage means the call worked but reported no usage. An old Claude Code version is the usual cause: 2.0.62 does not emit the event, 2.1.306 and 2.1.333 do.

To check by hand, run the underlying command from a temporary directory and read the line with `"type":"rate_limit_event"`:

    claude -p "reply with just: ok" --model haiku --output-format stream-json --verbose

- `rate_limit_info.unifiedWindows.<window>.utilization` is a fraction (0.87 means 87%).
- `rate_limit_info.unifiedWindows.<window>.resetsAt` is the reset time in Unix epoch seconds.
- Both scripts first make a slim call (`--system-prompt`, `--tools ''`, `--strict-mcp-config`, `--disable-slash-commands`, `--no-session-persistence`, hooks off through `--settings`), and repeat the plain call above once if the slim one reports nothing.
- Both scripts first try the binary of the session that runs them (`CLAUDE_CODE_EXECPATH`), then the binary bundled with the VS Code extension (`~/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude`, `claude.exe` on Windows), `claude` on PATH and `~/.local/bin/claude`.
- The number is for the account that binary is logged in with.
