$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$composeFile = Join-Path $projectRoot "docker-compose.local.yml"
$localEnv = Join-Path $projectRoot ".env.local.docker"
if (-not (Test-Path -LiteralPath $localEnv)) { Write-Host "Nothing to stop."; exit 0 }
docker compose --project-name zhixiao_ai_local --env-file $localEnv -f $composeFile down
