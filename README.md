# usage-check

A Claude Code skill that lets Claude check the current plan usage (weekly limit percent and reset time) from inside a session.

It makes it possible to give Claude a usage budget for a task, for example: "keep working until usage reaches 98%, then stop".

## Install

Clone into your personal skills folder:

    git clone https://github.com/shahabarvin/claude-usage-check ~/.claude/skills/usage-check

Windows (PowerShell):

    git clone https://github.com/shahabarvin/claude-usage-check "$HOME\.claude\skills\usage-check"

Start a new Claude Code session, then ask "how much usage is left?" or set a budget in your task.

## Use in a Claude Code cloud session

A cloud session starts on a fresh machine, so a personal skill is not there. Paste this into the session:

    Clone https://github.com/shahabarvin/claude-usage-check into ~/.claude/skills/usage-check, follow its SKILL.md and check my usage.

To have it in every cloud session of a repository, copy this folder into that repository as `.claude/skills/usage-check/` and commit it.

## How it works

Claude Code in headless mode (`claude -p --output-format stream-json --verbose`) emits a `rate_limit_event` line that contains the plan usage. The script makes one tiny Haiku call and prints that value.

- Needs a recent Claude Code version. 2.1.306 and 2.1.333 work, 2.0.62 is too old.
- The script first uses the binary of the session that runs it (`CLAUDE_CODE_EXECPATH`), so it also works where `claude` is not on PATH.
- When no usage comes back, the shell script prints what it tried and why it failed.
- Each check costs one small Haiku message: about 2,000 input tokens. The call runs without hooks and writes no transcript.
- Model-specific weekly limits (such as `seven_day_opus`) are printed when the plan has them.
- Usually only the weekly window is reported.
- The number is for the account logged in on the machine where it runs.

## Author

Shahab Avin
