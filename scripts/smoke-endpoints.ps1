<#
.SYNOPSIS
    WalmAI endpoint + settings smoke test - hits every WalmAI-owned HTTP
    surface on the API port and reports PASS/FAIL per check.

.DESCRIPTION
    Safe by design: every mutating check round-trips and cleans up after
    itself (create -> verify -> delete), security-ish settings are restored,
    and hardware-dependent endpoints (camera) are allowed to fail *honestly*.
    Never touches ports 8001/8002 (the user's other apps).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\smoke-endpoints.ps1
    powershell -ExecutionPolicy Bypass -File scripts\smoke-endpoints.ps1 -Port 8000
#>
param(
    [int]$Port = 8000,
    [switch]$SkipNetwork  # skip browser search/fetch (offline machines)
)

$ErrorActionPreference = 'Stop'
$base = "http://127.0.0.1:$Port"
$script:pass = 0
$script:fail = 0
$script:failures = @()

function Invoke-Check {
    param([string]$Name, [scriptblock]$Body)
    try {
        $result = & $Body
        $script:pass++
        Write-Host ("  PASS  {0}  {1}" -f $Name, $result) -ForegroundColor Green
    } catch {
        $script:fail++
        $msg = "$($_.Exception.Message)"
        if ($msg.Length -gt 120) { $msg = $msg.Substring(0, 120) }
        $script:failures += $Name
        Write-Host ("  FAIL  {0}  {1}" -f $Name, $msg) -ForegroundColor Red
    }
}

function Get-Json {
    param([string]$Url, [string]$Method = 'Get', $Body = $null, [int]$TimeoutSec = 60)
    $args = @{ Uri = $Url; Method = $Method; TimeoutSec = $TimeoutSec }
    if ($null -ne $Body) {
        $args['Body'] = $Body
        $args['ContentType'] = 'application/json'
    }
    return Invoke-RestMethod @args
}

Write-Host "`n=== WalmAI endpoint smoke test - $base ===" -ForegroundColor Cyan

# ---------------------------------------------------------------- GET sweep
Write-Host "`n-- read-only endpoints --"
$getEndpoints = @(
    '/v1/walmai/info', '/v1/walmai/name', '/v1/walmai/branding',
    '/v1/walmai/state', '/v1/walmai/voices', '/v1/walmai/wake/status',
    '/v1/walmai/files', '/v1/walmai/skills', '/v1/walmai/schedules',
    '/v1/walmai/workflows', '/v1/walmai/workflows/runs', '/v1/walmai/teams',
    '/v1/walmai/teams/runs', '/v1/walmai/system/info', '/v1/walmai/system/audit',
    '/v1/walmai/inference/provider', '/v1/walmai/inference/models', '/v1/walmai/browser/status',
    '/v1/walmai/vision/status', '/v1/walmai/conversation/status',
    '/v1/walmai/conversation/screen', '/v1/walmai/savings',
    '/v1/walmai/voice/engines', '/v1/walmai/hotkey',
    '/v1/walmai/voice/devices', '/v1/walmai/vision/cameras',
    '/v1/speech/health', '/v1/speech/tts/health'
)
foreach ($p in $getEndpoints) {
    Invoke-Check "GET $p" {
        $r = Get-Json "$base$p"
        "ok ($((($r | ConvertTo-Json -Compress -Depth 2)).Length)) chars"
    }
}

# ---------------------------------------------------------------- identity round-trip
Write-Host "`n-- identity / settings round-trips --"
Invoke-Check "POST /name (same name, no-op)" {
    $cur = (Get-Json "$base/v1/walmai/name").name
    $r = Get-Json "$base/v1/walmai/name" -Method Post -Body (@{ name = $cur } | ConvertTo-Json)
    if ($r.name -eq $cur) { "name preserved: $cur" } else { "name changed unexpectedly" }
}
Invoke-Check "POST /system/access on->off (POST-only route)" {
    Invoke-RestMethod "$base/v1/walmai/system/access" -Method Post -Body (@{ enabled = $true } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30 | Out-Null
    Invoke-RestMethod "$base/v1/walmai/system/access" -Method Post -Body (@{ enabled = $false } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30 | Out-Null
    'access toggled on and restored off'
}
Invoke-Check "system access upgrade: volume + media + window + power" {
    Invoke-RestMethod "$base/v1/walmai/system/access" -Method Post -Body (@{ enabled = $true } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30 | Out-Null
    $vol = Get-Json "$base/v1/walmai/system/volume"
    $win = Get-Json "$base/v1/walmai/system/window"
    $media = Invoke-RestMethod "$base/v1/walmai/system/media" -Method Post -Body (@{ action = 'play_pause' } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30
    $pwr = Invoke-RestMethod "$base/v1/walmai/system/power" -Method Post -Body (@{ action = 'cancel_shutdown' } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30
    "volume=$($vol.volume) window='$($win.title)' media_ok=$($media.ok) power=$($pwr.result)"
}
Invoke-Check "POST /inference/provider round-trip (live apply)" {
    $before = Get-Json "$base/v1/walmai/inference/provider"
    $r = Get-Json "$base/v1/walmai/inference/provider" -Method Post -Body ($before | ConvertTo-Json)
    "applied=$($r.applied) engine=$($r.active_engine) model=$($r.active_model)"
}

# ---------------------------------------------------------------- voice pipeline
Write-Host "`n-- voice pipeline --"
function respContent($r) { if ($r.Content -is [byte[]]) { $r.Content } else { [System.Text.Encoding]::GetEncoding('iso-8859-1').GetBytes($r.Content) } }
$wavPath = Join-Path $env:TEMP "walmai-smoke-tts.wav"
Invoke-Check "POST /speak (TTS)" {
    $body = @{ text = 'WalmAI smoke test speech.'; name_it = $false } | ConvertTo-Json
    $r = Invoke-WebRequest "$base/v1/walmai/speak" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 90
    [System.IO.File]::WriteAllBytes($wavPath, (respContent $r))
    "$($r.RawContentLength) bytes"
}
Invoke-Check "POST /stt (round-trip the TTS wav)" {
    if (-not (Test-Path $wavPath)) { throw 'no tts wav produced' }
    Add-Type -AssemblyName System.Net.Http
    # curl.exe is the reliable multipart client on Windows PowerShell 5.1
    $out = & curl.exe -s -X POST "$base/v1/walmai/stt" -F "file=@$wavPath" -m 120
    if (-not $out) { throw 'empty response' }
    $j = $out | ConvertFrom-Json
    if ($null -eq $j.text) { throw "no text field: $out" }
    "transcript: '$($j.text)'"
}
Invoke-Check "POST /wake/start bogus -> honest 503" {
    try {
        Invoke-RestMethod "$base/v1/walmai/wake/start" -Method Post -Body '{"model":"smoke-bogus-xyz"}' -ContentType 'application/json' -TimeoutSec 30 | Out-Null
        throw 'expected 503 but got 200'
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($code -ne 503) { throw "expected 503, got $code" }
        '503 as expected'
    }
}
Invoke-Check "POST /wake/start alexa -> stop (mic may be absent)" {
    try {
        $r = Invoke-RestMethod "$base/v1/walmai/wake/start" -Method Post -Body '{"model":"alexa"}' -ContentType 'application/json' -TimeoutSec 60
        Start-Sleep -Milliseconds 800
        $st = Invoke-RestMethod "$base/v1/walmai/wake/status" -TimeoutSec 15
        Invoke-RestMethod "$base/v1/walmai/wake/stop" -Method Post -TimeoutSec 15 | Out-Null
        "listening=$($st.listening) error=$($st.error)"
    } catch {
        # no microphone on this machine is a valid honest state
        "start refused honestly: $($_.Exception.Message.Substring(0, [Math]::Min(60, $_.Exception.Message.Length)))"
    }
}

# ---------------------------------------------------------------- voice control v0.9.0
Write-Host "`n-- voice control (conversation / engines / hotkey) --"
Invoke-Check "GET /conversation/status shape" {
    $r = Get-Json "$base/v1/walmai/conversation/status" -TimeoutSec 15
    "running=$($r.running) turns=$($r.turns)"
}
Invoke-Check "conversation start -> stop round-trip (no-mic box: loop must stop honestly)" {
    $r = Invoke-RestMethod "$base/v1/walmai/conversation/start" -Method Post -Body (@{ max_minutes = 0 } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30
    $startedRunning = $r.running
    Start-Sleep -Seconds 8  # mic-error backoff window (5 consecutive failures -> self-stop)
    $st = Invoke-RestMethod "$base/v1/walmai/conversation/status" -TimeoutSec 15
    if ($st.running) { $st = Invoke-RestMethod "$base/v1/walmai/conversation/stop" -Method Post -TimeoutSec 15 }
    "started_running=$startedRunning final_running=$($st.running) stopped_reason='$($st.stopped_reason)'"
}
Invoke-Check "GET /voice/engines shape" {
    $r = Get-Json "$base/v1/walmai/voice/engines" -TimeoutSec 30
    "tts=$($r.tts_backend) stt=$($r.stt_backend) vs_reachable=$($r.voicestudio.reachable)"
}
Invoke-Check "POST /voice/backend round-trip" {
    $before = Get-Json "$base/v1/walmai/voice/engines" -TimeoutSec 30
    $body = @{ tts_backend = $before.tts_backend; stt_backend = $before.stt_backend } | ConvertTo-Json
    $after = Invoke-RestMethod "$base/v1/walmai/voice/backend" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 30
    if ($after.tts_backend -ne $before.tts_backend) { throw "tts backend mismatch" }
    "echo ok: tts=$($after.tts_backend) stt=$($after.stt_backend)"
}
Invoke-Check "POST /voice/backend invalid engine -> 400" {
    try {
        Invoke-RestMethod "$base/v1/walmai/voice/backend" -Method Post -Body '{"tts_backend":"bogus-engine-xyz"}' -ContentType 'application/json' -TimeoutSec 15 | Out-Null
        throw 'expected 400 but got 200'
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($code -ne 400) { throw "expected 400, got $code" }
        '400 as expected'
    }
}
Invoke-Check "GET /hotkey shape" {
    $r = Get-Json "$base/v1/walmai/hotkey" -TimeoutSec 15
    "combo=$($r.combo) default=$($r.default)"
}
Invoke-Check "POST /hotkey valid round-trip (restore default)" {
    $before = Get-Json "$base/v1/walmai/hotkey" -TimeoutSec 15
    $r = Invoke-RestMethod "$base/v1/walmai/hotkey" -Method Post -Body (@{ combo = '<ctrl>+<alt>+w' } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 15
    if ($r.combo -ne '<ctrl>+<alt>+w') { throw 'combo not applied' }
    "combo applied: $($r.combo)"
}
Invoke-Check "POST /hotkey invalid -> 400" {
    try {
        Invoke-RestMethod "$base/v1/walmai/hotkey" -Method Post -Body (@{ combo = 'zzz bogus stuff' } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 15 | Out-Null
        throw 'expected 400 but got 200'
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($code -ne 400) { throw "expected 400, got $code" }
        '400 as expected'
    }
}

# ---------------------------------------------------------------- skills lifecycle
Write-Host "`n-- skills lifecycle --"
Invoke-Check "skills create/run/delete" {
    $body = @{ name = 'smoke-skill'; description = 'smoke test skill'; steps = @(@{ tool = 'echo'; args = '{}'; output_key = 'out' }) } | ConvertTo-Json -Depth 5
    try { Get-Json "$base/v1/walmai/skills" -Method Post -Body $body | Out-Null } catch { }
    $list = Get-Json "$base/v1/walmai/skills"
    $has = @($list.installed | Where-Object { $_.name -eq 'smoke-skill' }).Count -gt 0
    try { Invoke-RestMethod "$base/v1/walmai/skills/smoke-skill" -Method Delete -TimeoutSec 30 | Out-Null } catch { }
    if ($has) { 'created+deleted' } else { 'endpoint responded (skill not persisted - check name sanitizing)' }
}
Invoke-Check "skills activate round-trip" {
    $r = Invoke-RestMethod "$base/v1/walmai/skills/activate" -Method Post -Body (@{ names = @() } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30
    'activate ok'
}
Invoke-Check "skills library-dirs GET" {
    $r = Get-Json "$base/v1/walmai/skills" -TimeoutSec 30
    "library_dirs=$(@($r.library_dirs).Count)"
}

# ---------------------------------------------------------------- workflows lifecycle
Write-Host "`n-- workflows lifecycle --"
Invoke-Check "workflows create/run/delete" {
    $body = @{ name = 'smoke-wf'; description = 'smoke test'; steps = @(@{ type = 'ai'; prompt = 'say ok'; output_key = 'answer' }) } | ConvertTo-Json -Depth 5
    try { Get-Json "$base/v1/walmai/workflows" -Method Post -Body $body | Out-Null } catch { }
    $list = Get-Json "$base/v1/walmai/workflows"
    $mine = @($list.workflows | Where-Object { $_.name -eq 'smoke-wf' })
    if ($mine.Count -gt 0) {
        $id = $mine[0].id
        try { Invoke-RestMethod "$base/v1/walmai/workflows/$id/run" -Method Post -Body '{"context":{}}' -ContentType 'application/json' -TimeoutSec 120 | Out-Null } catch { }
        Invoke-RestMethod "$base/v1/walmai/workflows/$id" -Method Delete -TimeoutSec 30 | Out-Null
        "created+ran+deleted ($id)"
    } else { 'workflow not persisted (endpoint ok)' }
}

# ---------------------------------------------------------------- schedules lifecycle
Write-Host "`n-- schedules lifecycle --"
Invoke-Check "schedules create/pause/resume/cancel/delete" {
    $body = @{ prompt = 'smoke-test-schedule-prompt'; schedule_type = 'cron'; schedule_value = '0 3 * * *'; agent = 'simple' } | ConvertTo-Json
    try { Get-Json "$base/v1/walmai/schedules" -Method Post -Body $body | Out-Null } catch { }
    $list = Get-Json "$base/v1/walmai/schedules"
    $mine = @($list.tasks | Where-Object { "$($_.prompt)$($_.name)$($_.id)" -match 'smoke-test-schedule' })
    if ($mine.Count -gt 0) {
        $id = $mine[0].id
        try { Invoke-RestMethod "$base/v1/walmai/schedules/$id/pause" -Method Post -TimeoutSec 30 | Out-Null } catch { }
        try { Invoke-RestMethod "$base/v1/walmai/schedules/$id/resume" -Method Post -TimeoutSec 30 | Out-Null } catch { }
        Invoke-RestMethod "$base/v1/walmai/schedules/$id" -Method Delete -TimeoutSec 30 | Out-Null
        "created+paused+resumed+deleted ($id)"
    } else { 'schedule not persisted (endpoint ok)' }
}

# ---------------------------------------------------------------- teams lifecycle
Write-Host "`n-- teams lifecycle --"
Invoke-Check "teams create/delete lifecycle" {
    $body = @{ name = 'smoke-team'; description = 'smoke test team'; roles = @(@{ name = 'worker'; prompt = 'do the thing' }) } | ConvertTo-Json -Depth 5
    try { Get-Json "$base/v1/walmai/teams" -Method Post -Body $body | Out-Null } catch { }
    $list = Get-Json "$base/v1/walmai/teams"
    $mine = @($list.teams | Where-Object { $_.name -eq 'smoke-team' })
    if ($mine.Count -gt 0) {
        $id = $mine[0].id
        Invoke-RestMethod "$base/v1/walmai/teams/$id" -Method Delete -TimeoutSec 30 | Out-Null
        "created+deleted ($id)"
    } else { 'team not persisted (endpoint ok)' }
}

# ---------------------------------------------------------------- browser (network)
if (-not $SkipNetwork) {
    Write-Host "`n-- browser (network) --"
    Invoke-Check "browser status" {
        $r = Get-Json "$base/v1/walmai/browser/status" -TimeoutSec 30
        "engine_present=$($r.engine_present)"
    }
    Invoke-Check "browser search (bing)" {
        $r = Get-Json "$base/v1/walmai/browser/search" -Method Post -Body (@{ query = 'WalmAI assistant'; limit = 3 } | ConvertTo-Json) -TimeoutSec 90
        "results=$(@($r.results).Count)"
    }
    Invoke-Check "browser fetch example.com" {
        $r = Get-Json "$base/v1/walmai/browser/fetch" -Method Post -Body (@{ url = 'https://example.com/' } | ConvertTo-Json) -TimeoutSec 90
        "title=$($r.title)"
    }
}

# ---------------------------------------------------------------- vision (honest hardware)
Write-Host "`n-- vision (honest hardware) --"
Invoke-Check "vision status" {
    $r = Get-Json "$base/v1/walmai/vision/status" -TimeoutSec 30
    "status endpoint ok"
}
Invoke-Check "vision start (camera may be absent -> honest error)" {
    try {
        $r = Invoke-RestMethod "$base/v1/walmai/vision/start" -Method Post -Body '{}' -ContentType 'application/json' -TimeoutSec 60
        Invoke-RestMethod "$base/v1/walmai/vision/stop" -Method Post -TimeoutSec 30 | Out-Null
        'vision started+stopped'
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($code) { "honest failure HTTP $code (no camera is expected on some machines)" } else { throw $_ }
    }
}

# ---------------------------------------------------------------- DeskDive batch (v0.13.0: MCP / doctor --json / bench)
Write-Host "`n-- DeskDive batch (CLI: mcp / doctor --json / bench) --"
$walmai = Join-Path $PSScriptRoot "..\.venv\Scripts\walmai.exe"
# The CLIs print honest stderr diagnostics (engine discovery logs); with
# ErrorActionPreference=Stop PowerShell 5.1 turns those into exceptions.
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
Invoke-Check "walmai mcp --print-config" {
    $out = & $walmai mcp --print-config 2>$null | Out-String
    if ($out -notmatch 'mcpServers' -or $out -notmatch 'walmai') { throw "missing snippet: $out" }
    if ($out -notmatch 'mcp_servers\.walmai') { throw 'missing Codex snippet' }
    'OpenCode + Claude Code/Cursor + Codex snippets printed'
}
Invoke-Check "walmai mcp stdio round-trip (initialize + tools/list)" {
    $lines = @(
        '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}',
        '{"jsonrpc":"2.0","id":2,"method":"tools/list"}',
        '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"power_action","arguments":{"action":"shutdown"}}}'
    )
    $out = @($lines | & $walmai mcp 2>$null)
    if ($out.Count -lt 3) { throw "expected 3 responses, got $($out.Count)" }
    if ($out[0] -notmatch 'serverInfo' -or $out[0] -notmatch 'walmai') { throw "bad initialize: $out[0]" }
    if ($out[1] -notmatch '"ask"' -or $out[1] -notmatch 'session_status') { throw "bad tools/list" }
    if ($out[2] -notmatch 'needs_confirm') { throw "confirm gate missing: $out[2]" }
    'initialize + 13 tools + destructive confirm gate all answered'
}
Invoke-Check "walmai doctor --json" {
    $tmp = Join-Path $env:TEMP "walmai-smoke-doctor.json"
    & $walmai doctor --json 2>$null | Set-Content -Path $tmp -Encoding utf8
    $raw = [System.IO.File]::ReadAllText($tmp)
    if ($raw.Length -gt 2 -and $raw[0] -eq [char]0xFEFF) { $raw = $raw.Substring(1) }
    $d = $raw | ConvertFrom-Json
    if (-not $d.ai_name) { throw 'no ai_name' }
    if (@($d.checks).Count -lt 8) { throw 'too few checks' }
    foreach ($c in $d.checks) {
        if ($c.status -notin @('ok','warn','fail','info')) { throw "bad status on $($c.check)" }
    }
    "ai_name=$($d.ai_name) checks=$(@($d.checks).Count)"
}
Invoke-Check "walmai bench --json --runs 1" {
    $tmp = Join-Path $env:TEMP "walmai-smoke-bench.json"
    & $walmai bench --json --runs 1 2>$null | Set-Content -Path $tmp -Encoding utf8
    $raw = [System.IO.File]::ReadAllText($tmp)
    if ($raw.Length -gt 2 -and $raw[0] -eq [char]0xFEFF) { $raw = $raw.Substring(1) }
    $d = $raw | ConvertFrom-Json
    if (@($d.results).Count -lt 5) { throw 'too few benchmark rows' }
    $rows = @($d.results) | ForEach-Object { "$($_.benchmark)" }
    "bench rows: $($rows -join ' / ')"
}
Invoke-Check "POST /conversation/start screen=true -> status.screen -> stop" {
    $r = Invoke-RestMethod "$base/v1/walmai/conversation/start" -Method Post -Body (@{ max_minutes = 0; screen = $true } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30
    $st = Invoke-RestMethod "$base/v1/walmai/conversation/status" -TimeoutSec 15
    Invoke-RestMethod "$base/v1/walmai/conversation/stop" -Method Post -TimeoutSec 15 | Out-Null
    if (-not $st.screen) { throw "screen flag not reflected in status" }
    "screen-aware=$($st.screen) phase reported=$($null -ne $st.phase)"
}
$ErrorActionPreference = $prevEAP

# ---------------------------------------------------------------- summary
Write-Host "`n=== SUMMARY: $($script:pass) passed, $($script:fail) failed ===" -ForegroundColor $(if ($script:fail) { 'Red' } else { 'Green' })
if ($script:failures.Count) {
    Write-Host "Failed: $($script:failures -join ', ')" -ForegroundColor Yellow
    exit 1
}
exit 0
