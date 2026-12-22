# usage-check

Know your Claude plan usage (5-hour, weekly, per-model and team limits) from inside Claude Code at almost no token cost, and have Claude warned and handed off automatically before the limit cuts it off. It never reads your credentials.

Two parts in one folder:

- **A skill** Claude uses on request: "how much usage is left?", "keep working until 90%", "write a hand-off before the limit", "check every 10 minutes".
- **An automatic guard** (hooks): Claude is told where it stands as the limits approach and hands off near the cutoff, with nobody asking. It costs no tokens while usage is normal.

## Install

    git clone https://github.com/shahabarvin/claude-usage-check ~/.claude/skills/usage-check

Windows (PowerShell):

    git clone https://github.com/shahabarvin/claude-usage-check "$HOME\.claude\skills\usage-check"

Start a new Claude Code session. Claude Code loads the folder as a plugin (`usage-check@skills-dir`), skill and guard together; `claude plugin list` shows it. Update with `git -C ~/.claude/skills/usage-check pull`.

Needs Python 3 (standard library only). Without Python, the skill still reads the 5-hour and weekly limits through its shell and PowerShell scripts, and the guard stays off.

## What the guard does

| Usage | What Claude is told |
| --- | --- |
| Normal | Nothing. Zero tokens. |
| Notice (75%, or about 45 minutes left at the current pace from 65%) | One line, once: the window, the percentage, the reset time. |
| Wrap-up (95%) | Write `HANDOFF.md` and commit it, then continue only in small committed steps. New subagents are blocked; ending a turn with uncommitted work and no hand-off is sent back once. |
| Critical (98%) | Start nothing new, make sure the hand-off is current, tell the user, stop. |
| Limit hit | A script, not the model, writes an emergency snapshot to `HANDOFF.md`: branch, uncommitted files, the last request, open tasks. |
| After the reset | One line: a recent `HANDOFF.md` exists, read it before continuing. |

For a model-specific weekly limit (for example Fable), Claude is told that switching models escapes it.

Commands: `/usage-check:status` (the guard's view, with burn rate and data source), `/usage-check:handoff [notes]` (hand off now), `/usage-check:setup [uninstall]` (in the terminal, tap the status line for per-response data).

## How it keeps the cost down

The skill and the guard take the freshest free reading first:

1. Claude Code's own usage cache in `~/.claude.json` (it also carries the per-model and team limits), when it belongs to the signed-in account.
2. The guard's own cache, and in the terminal the status line feed.
3. The last paid check.

Only when those are too old does one tiny headless `claude -p` call run: about 2,000 Haiku input tokens, no hooks, no transcript. The skill allows 15 minutes by default (`--max-age N`, `--cached`, `--fresh`); the guard checks at most every 10 minutes, and only while Claude is working.

## Safety

- Nothing reads `.credentials.json`, the macOS Keychain or `CLAUDE_CODE_OAUTH_TOKEN`, and nothing calls a usage endpoint, unless you turn the guard's `api_fallback` on.
- From `~/.claude.json` only the usage cache and the current account id are read; a cache that belongs to another account is ignored.
- The paid check is an ordinary call of your own Claude Code binary.
- The guard writes only its data folder, the hand-off file and, with `/usage-check:setup`, your status line setting (with a backup). It never pushes.

## Configuration

Run `/plugin configure usage-check@skills-dir`, or put options in `~/.claude/usage-guard.json` (per project: `.claude/usage-guard.json`). The format is usage-guard's:

```json
{
  "notice_pct": 75, "wrapup_pct": 95, "critical_pct": 98,
  "handoff_file": "HANDOFF.md",
  "auto_commit": true,
  "wrapup_policy": "incremental",
  "headless_fallback": true, "headless_poll_sec": 600,
  "api_fallback": false
}
```

In a repository whose files are served publicly, gitignore `HANDOFF.md` and set `"auto_commit": false` in its `.claude/usage-guard.json`. Set `USAGE_GUARD_DISABLE=1` to switch the guard off for one shell.

## Use in a Claude Code cloud session

A cloud session starts on a fresh machine, so a personal skill is not there. Paste this into the session:

    Clone https://github.com/shahabarvin/claude-usage-check into ~/.claude/skills/usage-check, follow its SKILL.md and check my usage.

To have it in every cloud session of a repository, copy this folder into that repository as `.claude/skills/usage-check/` and commit it.

## How it works

Claude Code in headless mode (`claude -p --output-format stream-json --verbose`) emits a `rate_limit_event` line with the plan usage, and keeps a copy of the full usage report (what `/usage` shows) in `~/.claude.json`. Neither is a documented interface, so the code checks shapes and falls back cleanly.

- Needs a recent Claude Code version. 2.1.306 and 2.1.333 work; 2.0.62 is too old.
- The numbers are for the account signed in on the machine where it runs.

## Tests

    python3 -m unittest discover -s tests -v

## Credits

The automatic guard is based on [usage-guard](https://github.com/MohammadMD1383/claude-plugins/tree/main/plugins/usage-guard) by MohammadMD1383, used and changed under the MIT License; see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). The headless method is also offered to usage-guard itself ([PR #9](https://github.com/MohammadMD1383/claude-plugins/pull/9)).

## License

MIT, Copyright (c) 2026 Shahab Avin; see [LICENSE](LICENSE). The parts based on usage-guard keep their own MIT notice in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Author

Shahab Avin
