Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$candidateRoot = $PSScriptRoot
$sourceRoot = [System.IO.Path]::GetFullPath((Join-Path $candidateRoot "..\..\..\backend"))
$sourceManifestPath = Join-Path $candidateRoot "manifests\source-copy.json"
$candidateManifestPath = Join-Path $candidateRoot "manifests\candidate-files.sha256"
$failures = [System.Collections.Generic.List[string]]::new()

if (-not (Test-Path -LiteralPath $sourceManifestPath -PathType Leaf)) {
    throw "Missing source-copy manifest."
}
if (-not (Test-Path -LiteralPath $candidateManifestPath -PathType Leaf)) {
    throw "Missing candidate file manifest."
}

$sourceManifest = Get-Content -Raw -LiteralPath $sourceManifestPath | ConvertFrom-Json
foreach ($entry in $sourceManifest.files) {
    $sourcePath = Join-Path $sourceRoot ($entry.source -replace "/", "\")
    $candidatePath = Join-Path $candidateRoot ($entry.candidate -replace "/", "\")
    if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
        $failures.Add("Missing frozen source: $($entry.source)")
        continue
    }
    if (-not (Test-Path -LiteralPath $candidatePath -PathType Leaf)) {
        $failures.Add("Missing candidate copy: $($entry.candidate)")
        continue
    }
    $sourceHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $sourcePath).Hash
    $candidateHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $candidatePath).Hash
    if ($sourceHash -ne $entry.source_sha256) {
        $failures.Add("Frozen source drift: $($entry.source)")
    }
    if ($candidateHash -ne $entry.candidate_sha256 -or $candidateHash -ne $sourceHash) {
        $failures.Add("Candidate source mismatch: $($entry.candidate)")
    }
}

$candidateEntries = 0
foreach ($line in Get-Content -LiteralPath $candidateManifestPath) {
    if ([string]::IsNullOrWhiteSpace($line)) {
        continue
    }
    $parts = $line -split "`t", 2
    if ($parts.Count -ne 2 -or $parts[0] -notmatch "^[0-9A-F]{64}$") {
        $failures.Add("Invalid candidate manifest line: $line")
        continue
    }
    $candidateEntries += 1
    $relative = $parts[1] -replace "/", "\"
    $path = Join-Path $candidateRoot $relative
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        $failures.Add("Missing immutable candidate file: $($parts[1])")
        continue
    }
    $actualHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash
    if ($actualHash -ne $parts[0]) {
        $failures.Add("Immutable candidate drift: $($parts[1])")
    }
}

if ($failures.Count -ne 0) {
    throw ($failures -join [Environment]::NewLine)
}

[ordered]@{
    ticket = "TKT-AI-104-BE"
    source_files_verified = @($sourceManifest.files).Count
    candidate_files_verified = $candidateEntries
    mismatches = 0
} | ConvertTo-Json -Compress

