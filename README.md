# usage-check

A Claude Code skill that lets Claude check your plan usage (5-hour, weekly, per-model and team limits) from inside a session, at the lowest token cost, without touching your credentials.

Use it to ask "how much usage is left?", to give Claude a budget ("keep working until 90%, then stop"), or to have it write a hand-off before the limit cuts it off.

## Install

Clone into your personal skills folder:

    git clone https://github.com/shahabarvin/claude-usage-check ~/.claude/skills/usage-check

Windows (PowerShell):

    git clone https://github.com/shahabarvin/claude-usage-check "$HOME\.claude\skills\usage-check"

Start a new Claude Code session, then ask "how much usage is left?" or set a budget in your task. Needs Python 3 (standard library only); without it, the shell and PowerShell scripts still give the 5-hour and weekly limits.

## How it keeps the cost down

`scripts/usage.py` takes the freshest of three free local readings:

1. Claude Code's own usage cache in `~/.claude.json`. It also carries the per-model and team limits, but it is refreshed only now and then.
2. The cache of [usage-guard](https://github.com/MohammadMD1383/claude-plugins), if that plugin is installed.
3. Its own last paid check.

Only when all of them are older than the allowed age (15 minutes by default, `--max-age N` to change it) does it pay for one tiny headless `claude -p` call: about 2,000 Haiku input tokens, no hooks, no transcript. `--cached` never pays, `--fresh` always does. Every line says where the number came from and how old it is.

## Safety

- It never reads `.credentials.json`, the macOS Keychain or `CLAUDE_CODE_OAUTH_TOKEN`, and never calls a usage endpoint itself.
- From `~/.claude.json` it reads only the usage cache and the current account id, and ignores a cache that belongs to another account.
- The paid check is an ordinary call of your own Claude Code binary.

## With usage-guard

[usage-guard](https://github.com/MohammadMD1383/claude-plugins) watches the limits automatically through hooks and makes Claude hand off near the limit. The two work together: when usage-guard is installed, this skill reads its cache for free and tells Claude not to duplicate its warnings. The same headless method is proposed to usage-guard as an option that reads no token ([PR #9](https://github.com/MohammadMD1383/claude-plugins/pull/9)).

## Use in a Claude Code cloud session

A cloud session starts on a fresh machine, so a personal skill is not there. Paste this into the session:

    Clone https://github.com/shahabarvin/claude-usage-check into ~/.claude/skills/usage-check, follow its SKILL.md and check my usage.

To have it in every cloud session of a repository, copy this folder into that repository as `.claude/skills/usage-check/` and commit it.

## How it works

Claude Code in headless mode (`claude -p --output-format stream-json --verbose`) emits a `rate_limit_event` line with the plan usage, and keeps a cache of the full usage report (the one `/usage` shows) in `~/.claude.json`. The skill reads those; neither is a documented interface, so the script checks shapes and falls back cleanly.

- Needs a recent Claude Code version. 2.1.306 and 2.1.333 work; 2.0.62 is too old.
- The number is for the account logged in on the machine where it runs.

## Tests

    python3 -m unittest discover -s tests -v

## Author

Shahab Avin
