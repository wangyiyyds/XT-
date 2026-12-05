$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $projectRoot ".runtime"
$metadataPath = Join-Path $runtimeRoot "local-server.json"

if (-not (Test-Path -LiteralPath $metadataPath)) {
    Write-Host "Zhiying AI is not running."
    exit 0
}

$metadata = Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json
$process = Get-Process -Id $metadata.pid -ErrorAction SilentlyContinue

if ($process) {
    $recordedStart = [datetime]::Parse($metadata.started_at).ToUniversalTime()
    $actualStart = $process.StartTime.ToUniversalTime()
    $sameStart = [math]::Abs(($actualStart - $recordedStart).TotalSeconds) -lt 2
    if ($process.Path -ne $metadata.path -or -not $sameStart) {
        throw "The recorded process does not match the running process. Stop aborted."
    }
    taskkill.exe /PID $process.Id /T /F | Out-Null
}

Remove-Item -LiteralPath $metadataPath -Force
Write-Host "Zhiying AI stopped."
