param([switch]$NoBuild)
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$composeFile = Join-Path $projectRoot "docker-compose.local.yml"
$exampleEnv = Join-Path $projectRoot ".env.local.docker.example"
$localEnv = Join-Path $projectRoot ".env.local.docker"
$projectName = "zhixiao_ai_local"
$healthUrl = "http://127.0.0.1:8000/api/v1/health"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker CLI is unavailable." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker engine is not running. Start Docker Desktop and retry." }
if (-not (Test-Path -LiteralPath $localEnv)) {
    Copy-Item -LiteralPath $exampleEnv -Destination $localEnv
    Write-Host "Created local-only configuration: $localEnv"
}

$argsBase = @("compose", "--project-name", $projectName, "--env-file", $localEnv, "-f", $composeFile)
& docker @argsBase config --quiet
if ($LASTEXITCODE -ne 0) { throw "Local Compose configuration is invalid." }

if (-not $NoBuild) {
    $baseImages = @(
        "postgres:15-alpine",
        "redis:7-alpine",
        "node:22-alpine",
        "python:3.12-slim"
    )
    foreach ($image in $baseImages) {
        Write-Host "Pulling local deployment base image: $image"
        & docker pull $image
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to pull base image: $image. Check Docker Desktop DNS/proxy settings and retry."
        }
    }

    Write-Host "Building shared local application image: zhixiao-ai-local:latest"
    & docker @argsBase build backend --progress plain
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to build shared local application image."
    }
}

$argsUp = $argsBase + @("up", "-d", "--remove-orphans")
& docker @argsUp
if ($LASTEXITCODE -ne 0) { throw "Local Docker deployment failed." }

$ready = $false
for ($attempt = 0; $attempt -lt 60; $attempt++) {
    try { $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3; $ready = $true; break }
    catch { Start-Sleep -Seconds 2 }
}
& docker @argsBase ps
if (-not $ready) {
    & docker @argsBase logs --tail 100 backend
    throw "Health check did not become ready: $healthUrl"
}
Write-Host "Zhixiao AI local Docker deployment succeeded: http://127.0.0.1:8000/"
Write-Host "Local content-only mode is enabled; video generation and publishing are disabled."
Write-Host "Configure the selected model API key in the super-admin model page; environment variables remain an optional fallback."
