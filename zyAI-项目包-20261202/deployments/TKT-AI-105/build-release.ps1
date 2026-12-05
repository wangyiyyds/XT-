param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
)

$ErrorActionPreference = "Stop"
$deploymentRoot = $PSScriptRoot
$packageRoot = Join-Path $deploymentRoot "package\root"
$archive = Join-Path $deploymentRoot "package\TKT-AI-105-RC1.zip"
$manifest = Join-Path $deploymentRoot "package\source-files.sha256"
$archiveSidecar = "$archive.sha256"
$verifyRoot = Join-Path $deploymentRoot "verify-extract"

foreach ($path in @($packageRoot, $archive, $manifest, $archiveSidecar, $verifyRoot)) {
    if (Test-Path -LiteralPath $path) {
        throw "Refusing to overwrite existing release artifact: $path"
    }
}

New-Item -ItemType Directory -Path $packageRoot -Force | Out-Null
foreach ($name in @("Dockerfile", ".dockerignore", "docker-compose.yml", "docker-compose.production.yml")) {
    Copy-Item -LiteralPath (Join-Path $ProjectRoot $name) -Destination (Join-Path $packageRoot $name)
}

foreach ($directory in @("backend", "frontend")) {
    $source = Join-Path $ProjectRoot $directory
    $destination = Join-Path $packageRoot $directory
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    & robocopy $source $destination /E /XD .local .venv __pycache__ .pytest_cache .ruff_cache node_modules dist evidence /XF *.pyc *.pyo *.db *.sqlite *.sqlite3 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) {
        throw "robocopy failed for $directory with exit code $LASTEXITCODE"
    }
}

$files = @(Get-ChildItem -LiteralPath $packageRoot -Recurse -File -Force | Sort-Object FullName)
$prohibited = @($files | Where-Object {
    $relative = $_.FullName.Substring($packageRoot.Length + 1).Replace("\", "/")
    $relative -match '(^|/)(\.env($|\.)|\.local|\.venv|__pycache__|\.pytest_cache|\.ruff_cache|node_modules|dist|evidence)(/|$)' -or
    $relative -match '\.(pyc|pyo|db|sqlite|sqlite3)$'
})
if ($prohibited.Count -ne 0) {
    throw "Prohibited paths entered the package: $($prohibited.FullName -join ', ')"
}

$lines = foreach ($file in $files) {
    $relative = $file.FullName.Substring($packageRoot.Length + 1).Replace("\", "/")
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $file.FullName).Hash.ToLowerInvariant()
    "$hash *$relative"
}
[System.IO.File]::WriteAllText($manifest, (($lines -join "`n") + "`n"), [System.Text.UTF8Encoding]::new($false))

Compress-Archive -Path (Join-Path $packageRoot "*") -DestinationPath $archive -CompressionLevel Optimal
$archiveHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
[System.IO.File]::WriteAllText($archiveSidecar, "$archiveHash *TKT-AI-105-RC1.zip`n", [System.Text.UTF8Encoding]::new($false))

New-Item -ItemType Directory -Path $verifyRoot -Force | Out-Null
Expand-Archive -LiteralPath $archive -DestinationPath $verifyRoot
$verifyFiles = @(Get-ChildItem -LiteralPath $verifyRoot -Recurse -File -Force | Sort-Object FullName)
$verifyLines = foreach ($file in $verifyFiles) {
    $relative = $file.FullName.Substring($verifyRoot.Length + 1).Replace("\", "/")
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $file.FullName).Hash.ToLowerInvariant()
    "$hash *$relative"
}
if (($lines -join "`n") -cne ($verifyLines -join "`n")) {
    throw "Extracted archive does not match source-files.sha256"
}

$manifestHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $manifest).Hash.ToLowerInvariant()
[pscustomobject]@{
    file_count = $files.Count
    total_bytes = ($files | Measure-Object Length -Sum).Sum
    prohibited_path_hits = $prohibited.Count
    source_manifest_sha256 = $manifestHash
    archive_sha256 = $archiveHash
    archive_bytes = (Get-Item -LiteralPath $archive).Length
    extracted_file_count = $verifyFiles.Count
    extracted_manifest_match = $true
} | ConvertTo-Json
