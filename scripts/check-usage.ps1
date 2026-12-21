# Prints the current Claude plan usage (weekly / 5-hour) by making one tiny
# headless Haiku call and reading the rate_limit_event from the stream output.

# Prefer the binary of the Claude Code session running this script: Claude Code
# sets CLAUDE_CODE_EXECPATH for the commands it runs. It can also be node, so it
# must answer --version as Claude Code. Next, a CLI on PATH can be too old to
# emit rate_limit_event, so the newest binary bundled with the VS Code extension
# comes before it.
$exe = $null
if ($env:CLAUDE_CODE_EXECPATH -and (Test-Path -LiteralPath $env:CLAUDE_CODE_EXECPATH)) {
    $version = & $env:CLAUDE_CODE_EXECPATH --version 2>$null | Select-Object -First 1
    if ($version -like '*Claude Code*') { $exe = $env:CLAUDE_CODE_EXECPATH }
}
if (-not $exe) {
    $exe = Get-ChildItem "$HOME\.vscode\extensions" -Directory -Filter 'anthropic.claude-code-*' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        ForEach-Object { Join-Path $_.FullName 'resources\native-binary\claude.exe' } |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $exe) { $exe = (Get-Command claude -ErrorAction SilentlyContinue).Source }
if (-not $exe -and (Test-Path "$HOME\.local\bin\claude.exe")) { $exe = "$HOME\.local\bin\claude.exe" }
if (-not $exe) { 'Claude Code binary not found.'; exit 1 }

# "Slim" keeps the check small: about 2,000 input tokens instead of about 45,000
# (no Claude Code system prompt, tools, MCP servers or skills), no hooks, and no
# transcript on disk. If it reports nothing (for example a version that does not
# know one of the flags), the original call runs once.
$base = @('-p', 'reply with just: ok', '--model', 'haiku', '--output-format', 'stream-json', '--verbose')
$slim = @('--effort', 'low', '--system-prompt', 'Reply with ok.', '--tools', '', '--strict-mcp-config',
    '--disable-slash-commands', '--no-session-persistence', '--settings', '{"disableAllHooks":true}')
Push-Location ([IO.Path]::GetTempPath())
try {
    $lines = & $exe @base @slim 2>$null
    if (-not ($lines -match '"type":"rate_limit_event"')) { $lines = & $exe @base 2>$null }
} finally { Pop-Location }

$windows = @{}
foreach ($line in $lines) {
    try { $o = $line | ConvertFrom-Json } catch { continue }
    if ($o.type -ne 'rate_limit_event') { continue }
    $info = $o.rate_limit_info
    if ($info.unifiedWindows) {
        foreach ($w in $info.unifiedWindows.PSObject.Properties) { $windows[$w.Name] = $w.Value }
    } elseif ($info.rateLimitType) {
        $windows[$info.rateLimitType] = [pscustomobject]@{ utilization = $info.utilization; resetsAt = $info.resetsAt }
    }
    "status: $($info.status)"
}

if ($windows.Count -eq 0) { 'No rate limit data returned.'; exit 1 }
foreach ($name in $windows.Keys) {
    $w = $windows[$name]
    $pct = if ($null -ne $w.utilization) { '{0:P0}' -f [double]$w.utilization } else { 'n/a' }
    $reset = if ($w.resetsAt) { [DateTimeOffset]::FromUnixTimeSeconds($w.resetsAt).LocalDateTime.ToString('yyyy-MM-dd HH:mm') } else { 'n/a' }
    "{0}: {1} used, resets {2} (local)" -f $name, $pct, $reset
}
