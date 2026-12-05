$ErrorActionPreference = "Stop"
$packageRoot = Join-Path $PSScriptRoot "package\root"
$archive = Join-Path $PSScriptRoot "package\TKT-AI-105-RC1.zip"
$sidecar = "$archive.sha256"
$verifyRoot = Join-Path $PSScriptRoot "verify-portable"
$expectedOldHash = "82BC8B8BA9E399D23C0E17D48431A1BD7581B3DEA6B777FE5C1DF29F37357995"

if (-not (Test-Path -LiteralPath $packageRoot -PathType Container)) {
    throw "Missing package root"
}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ne $expectedOldHash) {
    throw "Refusing to replace an unexpected archive"
}
if (Test-Path -LiteralPath $verifyRoot) {
    throw "Refusing to overwrite existing portable verification directory"
}

Remove-Item -LiteralPath $archive, $sidecar -Force
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open($archive, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($file in Get-ChildItem -LiteralPath $packageRoot -Recurse -File -Force | Sort-Object FullName) {
        $entryName = $file.FullName.Substring($packageRoot.Length + 1).Replace("\", "/")
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $zip,
            $file.FullName,
            $entryName,
            [System.IO.Compression.CompressionLevel]::Optimal
        ) | Out-Null
    }
}
finally {
    $zip.Dispose()
}

$archiveHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
[System.IO.File]::WriteAllText($sidecar, "$archiveHash *TKT-AI-105-RC1.zip`n", [System.Text.UTF8Encoding]::new($false))

New-Item -ItemType Directory -Path $verifyRoot -Force | Out-Null
[System.IO.Compression.ZipFile]::ExtractToDirectory($archive, $verifyRoot)
$sourceLines = Get-Content -LiteralPath (Join-Path $PSScriptRoot "package\source-files.sha256") -Encoding utf8
$actualLines = foreach ($file in Get-ChildItem -LiteralPath $verifyRoot -Recurse -File -Force | Sort-Object FullName) {
    $relative = $file.FullName.Substring($verifyRoot.Length + 1).Replace("\", "/")
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $file.FullName).Hash.ToLowerInvariant()
    "$hash *$relative"
}
if (($sourceLines -join "`n") -cne ($actualLines -join "`n")) {
    throw "Portable archive verification mismatch"
}

$entryCheck = [System.IO.Compression.ZipFile]::OpenRead($archive)
try {
    $backslashEntries = @($entryCheck.Entries | Where-Object { $_.FullName.Contains("\") })
    if ($backslashEntries.Count -ne 0) {
        throw "Portable archive still contains backslash paths"
    }
    $entryCount = $entryCheck.Entries.Count
}
finally {
    $entryCheck.Dispose()
}

[pscustomobject]@{
    archive_sha256 = $archiveHash
    archive_bytes = (Get-Item -LiteralPath $archive).Length
    entry_count = $entryCount
    backslash_entry_count = 0
    extracted_manifest_match = $true
} | ConvertTo-Json
