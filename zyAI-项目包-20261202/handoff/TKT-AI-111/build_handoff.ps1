$ErrorActionPreference = 'Stop'

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { $env:TKT_AI_111_SCRIPT_ROOT }
if (-not $scriptRoot) { throw '无法确定交接脚本目录' }
$projectRoot = (Resolve-Path (Join-Path $scriptRoot '..\..')).Path
$handoffRoot = $scriptRoot
$packageName = '智营AI完整换机交接_20260804'
$zipPath = "D:\$packageName.zip"
$verifyRoot = "D:\${packageName}_verify_$([Guid]::NewGuid().ToString('N'))"
$top = "$packageName/"

if (Test-Path -LiteralPath $zipPath) {
    throw "目标ZIP已存在，为避免覆盖已停止：$zipPath"
}

function Test-ExcludedFile([IO.FileInfo]$file) {
    $name = $file.Name
    if ($name -match '^\.env($|\.)' -and $name -notmatch '(?i)example$') { return $true }
    if ($file.Extension -match '^(?i)\.(db|sqlite|sqlite3|pem|key|p12|pfx)$') { return $true }
    if ($file.Extension -match '^(?i)\.(log|pid)$') { return $true }
    if ($name -match '^(?i)(id_rsa|id_ed25519|cookies|login data|credentials\.json)$') { return $true }
    return $false
}

function Get-Sha256([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
}

$rootFiles = @(
    '从这里开始.txt',
    'CODEX_接管指令.txt',
    '当前进度与下一步.md',
    '排除与安全说明.md',
    '验证交接包.ps1'
)

$items = New-Object System.Collections.Generic.List[object]
foreach ($name in $rootFiles) {
    $source = Join-Path $handoffRoot $name
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "缺少交接文件：$name" }
    $items.Add([pscustomobject]@{ Source = $source; Relative = $name })
}

$projectFiles = Get-ChildItem -LiteralPath $projectRoot -Recurse -Force -File | Where-Object {
    -not (Test-ExcludedFile $_)
}
foreach ($file in $projectFiles) {
    $relative = $file.FullName.Substring($projectRoot.Length + 1).Replace('\', '/')
    if ($relative -match '(^|/)\.env($|\.)' -and $relative -notmatch '(?i)example$') {
        throw "环境文件排除门失效：$relative"
    }
    $items.Add([pscustomobject]@{
        Source = $file.FullName
        Relative = "ai-content-marketing-platform/$relative"
    })
}

$duplicate = $items | Group-Object Relative | Where-Object Count -gt 1
if ($duplicate) { throw "交接包相对路径重复：$($duplicate.Name -join ', ')" }

Write-Output "SELECTED_FILES=$($items.Count)"

$manifestLines = New-Object System.Collections.Generic.List[string]
$index = 0
foreach ($item in $items) {
    $index++
    $sourceItem = Get-Item -LiteralPath $item.Source
    $manifestLines.Add("$(Get-Sha256 $item.Source)`t$($sourceItem.Length)`t$($item.Relative)")
    if ($index % 1000 -eq 0) { Write-Output "HASHED=$index/$($items.Count)" }
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zipStream = [IO.File]::Open($zipPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
try {
    $archive = New-Object IO.Compression.ZipArchive($zipStream, [IO.Compression.ZipArchiveMode]::Create, $false, [Text.Encoding]::UTF8)
    try {
        $index = 0
        foreach ($item in $items) {
            $index++
            $entryName = $top + $item.Relative.Replace('\', '/')
            if ($entryName -match '(^|/)\.\.(/|$)' -or $entryName -match '^[A-Za-z]:' -or $entryName.Contains('\')) {
                throw "非法ZIP条目：$entryName"
            }
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $archive,
                $item.Source,
                $entryName,
                [IO.Compression.CompressionLevel]::Optimal
            ) | Out-Null
            if ($index % 1000 -eq 0) { Write-Output "PACKED=$index/$($items.Count)" }
        }

        $manifestEntry = $archive.CreateEntry($top + '文件清单.sha256', [IO.Compression.CompressionLevel]::Optimal)
        $writer = New-Object IO.StreamWriter($manifestEntry.Open(), (New-Object Text.UTF8Encoding($false)))
        try {
            $writer.WriteLine('# SHA256<TAB>字节数<TAB>相对路径')
            foreach ($line in $manifestLines) { $writer.WriteLine($line) }
        } finally {
            $writer.Dispose()
        }
    } finally {
        $archive.Dispose()
    }
} finally {
    $zipStream.Dispose()
}

$readArchive = [IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    $entryNames = @($readArchive.Entries | ForEach-Object FullName)
    $expectedNames = @($items | ForEach-Object { $top + $_.Relative.Replace('\', '/') }) + @($top + '文件清单.sha256')
    $badNames = @($entryNames | Where-Object { $_ -match '(^|/)\.\.(/|$)' -or $_ -match '^[A-Za-z]:' -or $_.Contains('\') })
    if ($badNames.Count -gt 0) { throw "ZIP存在非法条目：$($badNames -join ', ')" }
    $missing = @($expectedNames | Where-Object { $_ -notin $entryNames })
    $extra = @($entryNames | Where-Object { $_ -notin $expectedNames })
    if ($missing.Count -gt 0 -or $extra.Count -gt 0) {
        throw "ZIP条目不一致：missing=$($missing.Count), extra=$($extra.Count)"
    }
} finally {
    $readArchive.Dispose()
}

New-Item -ItemType Directory -Path $verifyRoot | Out-Null
try {
    [IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $verifyRoot)
    $verifyScript = Join-Path $verifyRoot "$packageName\验证交接包.ps1"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $verifyScript
    if ($LASTEXITCODE -ne 0) { throw "独立解压验证脚本失败：exit $LASTEXITCODE" }
} finally {
    $resolvedVerify = [IO.Path]::GetFullPath($verifyRoot)
    if (-not $resolvedVerify.StartsWith('D:\智营AI完整换机交接_20260804_verify_', [StringComparison]::OrdinalIgnoreCase)) {
        throw "拒绝清理未验证路径：$resolvedVerify"
    }
    if (Test-Path -LiteralPath $resolvedVerify) {
        Remove-Item -LiteralPath $resolvedVerify -Recurse -Force
    }
}

$zipItem = Get-Item -LiteralPath $zipPath
$zipHash = Get-Sha256 $zipPath
Write-Output "ZIP=$zipPath"
Write-Output "ZIP_BYTES=$($zipItem.Length)"
Write-Output "ZIP_SHA256=$zipHash"
Write-Output "VERIFIED_FILES=$($items.Count)"
