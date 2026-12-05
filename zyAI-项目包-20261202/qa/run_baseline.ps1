[CmdletBinding()]
param(
    [switch]$MatrixOnly
)

$ErrorActionPreference = 'Stop'
$qaDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectDir = Split-Path -Parent $qaDir
$matrixPath = Join-Path $qaDir 'TRACEABILITY_MATRIX.md'

if (-not (Test-Path -LiteralPath $matrixPath -PathType Leaf)) {
    throw "Missing traceability matrix: $matrixPath"
}

$matrix = Get-Content -LiteralPath $matrixPath -Encoding utf8
$rows = $matrix | Where-Object { $_ -match '^\|\s*QA-[A-Z0-9-]+\s*\|' }
if ($rows.Count -eq 0) {
    throw 'Traceability matrix contains no QA test rows.'
}

$ids = foreach ($row in $rows) {
    if ($row -match '^\|\s*(QA-[A-Z0-9-]+)\s*\|') { $Matches[1] }
}
$duplicates = $ids | Group-Object | Where-Object Count -gt 1
if ($duplicates) {
    throw "Duplicate test IDs: $($duplicates.Name -join ', ')"
}

$allowedStatuses = @(
    'READY_BASELINE',
    'BLOCKED_BY_GATE',
    'PASS_BASELINE',
    'PASS_GATE',
    'REVISE_PENDING'
)
foreach ($row in $rows) {
    $cells = $row.Split('|') | ForEach-Object Trim
    $status = $cells[6]
    $entry = $cells[5]
    if ($status -notin $allowedStatuses) {
        throw "Invalid status '$status' in row $($cells[1])"
    }
    if ([string]::IsNullOrWhiteSpace($entry) -or $entry -eq 'N/A') {
        throw "Missing execution entry in row $($cells[1])"
    }
}

Write-Host "Matrix validation passed: $($ids.Count) unique test IDs."

if ($MatrixOnly) {
    Write-Host 'Matrix-only validation completed; backend and frontend checks were not run.'
    exit 0
}

$python = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python runtime not found: $python"
}

Push-Location (Join-Path $projectDir 'backend')
try {
    & $python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Backend pytest failed with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}

if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
    throw 'pnpm is not available on PATH.'
}

Push-Location (Join-Path $projectDir 'frontend')
try {
    & pnpm run typecheck
    if ($LASTEXITCODE -ne 0) { throw "Frontend typecheck failed with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}

Write-Host 'TKT-AI-101-QA baseline checks passed.'
