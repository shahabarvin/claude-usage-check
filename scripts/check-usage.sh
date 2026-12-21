#!/bin/sh
# Prints the current Claude plan usage by making one tiny headless Haiku call
# and reading the rate_limit_event from the stream output.
# Runs on macOS, Linux and in Claude Code cloud sessions. When no usage comes
# back it prints what it tried and why, so the reason can be reported.

cd "${TMPDIR:-/tmp}" || exit 1

# Candidate binaries, best first.
# - CLAUDE_CODE_EXECPATH is set by Claude Code for the commands it runs. When it
#   is the claude binary itself it is the newest one on the machine, and in a
#   cloud session claude may not be on PATH at all. It can also be node, so
#   every candidate has to answer --version as Claude Code.
# - A CLI on PATH can be too old to emit rate_limit_event, so the newest binary
#   bundled with the VS Code extension comes before it, and the native
#   installer's folder after it. Each one is tried until one reports usage.
ext=$(ls -t "$HOME"/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude \
  "$HOME"/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe 2>/dev/null | head -n 1)
candidates="${CLAUDE_CODE_EXECPATH:-}
$ext
$(command -v claude 2>/dev/null)
$HOME/.local/bin/claude"

err_file=$(mktemp 2>/dev/null) || err_file="./check-usage-$$.err"
trap 'rm -f "$err_file"' EXIT

# One check. "slim" keeps it small: about 2,000 input tokens instead of about
# 45,000 (no Claude Code system prompt, tools, MCP servers or skills), no hooks,
# and no transcript on disk. "plain" is the original call, for versions that do
# not know one of the slim flags. stdin is /dev/null because claude -p reads
# stdin, which in the loop below is the candidate list.
run_check() {
  if [ "$2" = slim ]; then
    "$1" -p 'reply with just: ok' --model haiku --output-format stream-json --verbose \
      --effort low --system-prompt 'Reply with ok.' --tools '' --strict-mcp-config \
      --disable-slash-commands --no-session-persistence --settings '{"disableAllHooks":true}' \
      </dev/null 2>"$err_file"
  else
    "$1" -p 'reply with just: ok' --model haiku --output-format stream-json --verbose \
      </dev/null 2>"$err_file"
  fi
}

tried=
report=
events=
while IFS= read -r exe; do
  [ -n "$exe" ] && [ -x "$exe" ] || continue
  printf '%s\n' "$tried" | grep -Fxq "$exe" && continue
  tried="$tried
$exe"
  version=$("$exe" --version </dev/null 2>/dev/null | head -n 1)
  case "$version" in
    *"Claude Code"*) ;;
    *) report="$report
tried $exe: not a Claude Code binary"; continue ;;
  esac
  out=$(run_check "$exe" slim)
  events=$(printf '%s\n' "$out" | grep '"type":"rate_limit_event"')
  if [ -z "$events" ]; then
    out=$(run_check "$exe" plain)
    events=$(printf '%s\n' "$out" | grep '"type":"rate_limit_event"')
  fi
  [ -n "$events" ] && break
  source=$(printf '%s\n' "$out" | grep -o '"apiKeySource":"[^"]*"' | head -n 1 | cut -d'"' -f4)
  result=$(printf '%s\n' "$out" | grep '"type":"result"' | grep -o '"result":"[^"]*"' | head -n 1 | cut -d'"' -f4)
  err=$(head -c 300 "$err_file" | tr '\r\n' '  ' | sed 's/ *$//')
  report="$report
tried $exe ($version): api key source: ${source:-n/a}; result: ${result:-none}; stderr: ${err:-none}"
done <<EOF
$candidates
EOF

if [ -z "$events" ]; then
  echo "No rate limit data returned."
  if [ -n "$report" ]; then
    printf '%s\n' "$report" | sed '/^$/d'
  else
    echo "No Claude Code binary found (looked at CLAUDE_CODE_EXECPATH, PATH, ~/.local/bin and the VS Code extension)."
  fi
  # Names only, never values: shows which kind of login this machine has.
  names=$(env | grep -oE '^(ANTHROPIC_API_KEY|ANTHROPIC_AUTH_TOKEN|ANTHROPIC_BASE_URL|CLAUDE_CODE_OAUTH_TOKEN|CLAUDE_CODE_USE_BEDROCK|CLAUDE_CODE_USE_VERTEX)=' | tr -d '=' | tr '\n' ' ' | sed 's/ *$//')
  echo "auth env vars set: ${names:-none}"
  if [ -f "$HOME/.claude/.credentials.json" ]; then
    echo "login file ~/.claude/.credentials.json: present"
  else
    echo "login file ~/.claude/.credentials.json: absent"
  fi
  exit 1
fi

if command -v python3 >/dev/null 2>&1; then
  printf '%s\n' "$events" | python3 -c '
import json, sys, time
status, windows = None, {}
for line in sys.stdin:
    if not line.strip():
        continue
    info = json.loads(line).get("rate_limit_info") or {}
    status = info.get("status", status)
    if info.get("unifiedWindows"):
        windows.update(info["unifiedWindows"])
    elif info.get("rateLimitType"):
        windows[info["rateLimitType"]] = {"utilization": info.get("utilization"), "resetsAt": info.get("resetsAt")}
print("status:", status)
for name, w in windows.items():
    u, r = w.get("utilization"), w.get("resetsAt")
    pct = "n/a" if u is None else "%d%%" % round(u * 100)
    reset = "n/a" if not r else time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(r))
    print("%s: %s used, resets %s" % (name, pct, reset))
'
else
  # No python3: print the raw events. utilization is a fraction, resetsAt is
  # epoch seconds.
  printf '%s\n' "$events"
fi
