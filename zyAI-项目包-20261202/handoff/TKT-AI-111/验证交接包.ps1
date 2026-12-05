$ErrorActionPreference = 'Stop'
$packageRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$manifestFiles = @(Get-ChildItem -LiteralPath $packageRoot -File -Filter '*.sha256')
if ($manifestFiles.Count -ne 1) {
    throw "Expected exactly one SHA256 manifest, found $($manifestFiles.Count)."
}
$manifestPath = $manifestFiles[0].FullName
$manifest = Get-Content -LiteralPath $manifestPath -Encoding UTF8 | Where-Object {
    $_ -and -not $_.StartsWith('#')
}
$failures = New-Object System.Collections.Generic.List[string]
foreach ($line in $manifest) {
    $parts = $line -split '\t', 3
    if ($parts.Count -ne 3) {
        $failures.Add("Invalid manifest line: $line")
        continue
    }
    $expectedHash, $expectedSize, $relativePath = $parts
    $target = Join-Path $packageRoot ($relativePath -replace '/', [IO.Path]::DirectorySeparatorChar)
    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
        $failures.Add("Missing file: $relativePath")
        continue
    }
    $item = Get-Item -LiteralPath $target
    if ($item.Length -ne [long]$expectedSize) {
        $failures.Add("Size mismatch: $relativePath")
        continue
    }
    $actualHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash
    if ($actualHash -ne $expectedHash) {
        $failures.Add("Hash mismatch: $relativePath")
    }
}
$forbidden = Get-ChildItem -LiteralPath $packageRoot -Recurse -Force -File | Where-Object {
    ($_.Name -match '^\.env($|\.)' -and $_.Name -notmatch '(?i)example$') -or
    $_.Extension -match '^(?i)\.(db|sqlite|sqlite3|pem|key|p12|pfx|log|pid)$' -or
    $_.Name -match '^(?i)(id_rsa|id_ed25519|cookies|login data|credentials\.json)$'
}
foreach ($item in $forbidden) {
    $failures.Add("Forbidden file: $($item.FullName.Substring($packageRoot.Length + 1))")
}
if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Error $_ }
    throw "Handoff validation failed: $($failures.Count) problem(s)."
}
Write-Host "Handoff validation passed: $($manifest.Count) manifest files; no forbidden files."
