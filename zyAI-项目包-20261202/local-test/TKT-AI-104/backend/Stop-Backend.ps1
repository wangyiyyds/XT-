Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$candidateRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$statePath = Join-Path $candidateRoot ".local\backend-process.json"

if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) {
    [ordered]@{
        ticket = "TKT-AI-104-BE"
        stopped = $false
        reason = "no candidate process state"
    } | ConvertTo-Json -Compress
    exit 0
}

$state = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
if ([System.IO.Path]::GetFullPath([string]$state.candidate_root) -ne $candidateRoot) {
    throw "Process state belongs to a different candidate root."
}

$candidateProcessId = [int]$state.process_id
$process = Get-Process -Id $candidateProcessId -ErrorAction SilentlyContinue
if ($null -eq $process) {
    Remove-Item -LiteralPath $statePath
    [ordered]@{
        ticket = "TKT-AI-104-BE"
        stopped = $false
        reason = "recorded process already exited"
    } | ConvertTo-Json -Compress
    exit 0
}

$recordedExecutable = [System.IO.Path]::GetFullPath([string]$state.python_executable)
$actualExecutable = [System.IO.Path]::GetFullPath($process.Path)
if ($actualExecutable -ne $recordedExecutable) {
    throw "Recorded PID executable does not match; refusing to stop it."
}

Stop-Process -Id $candidateProcessId
$process.WaitForExit(5000) | Out-Null
if (-not $process.HasExited) {
    Stop-Process -Id $candidateProcessId -Force
    $process.WaitForExit(5000) | Out-Null
}
if (-not $process.HasExited) {
    throw "Candidate process did not stop."
}

Remove-Item -LiteralPath $statePath
[ordered]@{
    ticket = "TKT-AI-104-BE"
    stopped = $true
    process_id = $candidateProcessId
    port = [int]$state.port
} | ConvertTo-Json -Compress

