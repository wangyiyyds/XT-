param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 18081,
    [string]$PythonExecutable = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$candidateRoot = $PSScriptRoot
$runtimeRoot = Join-Path $candidateRoot ".local"
$logRoot = Join-Path $runtimeRoot "logs"
$statePath = Join-Path $runtimeRoot "backend-process.json"
$sharedEnvironmentPath = [System.IO.Path]::GetFullPath((Join-Path $candidateRoot "..\.env"))

if (Test-Path -LiteralPath $sharedEnvironmentPath) {
    throw "Refusing to start while a shared TKT-AI-104 .env exists."
}

& (Join-Path $candidateRoot "Verify-Candidate.ps1") | Out-Null

if ([string]::IsNullOrWhiteSpace($PythonExecutable)) {
    $PythonExecutable = Join-Path $candidateRoot "..\..\..\backend\.venv\Scripts\python.exe"
}
$PythonExecutable = [System.IO.Path]::GetFullPath($PythonExecutable)
if (-not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {
    throw "Python executable not found: $PythonExecutable"
}

New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
if (Test-Path -LiteralPath $statePath -PathType Leaf) {
    $prior = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
    $priorProcess = Get-Process -Id ([int]$prior.process_id) -ErrorAction SilentlyContinue
    if ($null -ne $priorProcess) {
        throw "Candidate backend is already recorded as running with PID $($prior.process_id)."
    }
    Remove-Item -LiteralPath $statePath
}

$portProbe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
try {
    $portProbe.Start()
}
catch {
    throw "Loopback port $Port is unavailable."
}
finally {
    $portProbe.Stop()
}

$databasePath = (Join-Path $runtimeRoot "tkt-ai-104.db").Replace("\", "/")
$videoRoot = (Join-Path $runtimeRoot "video-jobs").Replace("\", "/")
$mediaRoot = (Join-Path $runtimeRoot "media").Replace("\", "/")
$env:ENVIRONMENT = "test"
$env:DATABASE_URL = "sqlite+aiosqlite:///$databasePath"
$env:AUTO_CREATE_SCHEMA = "false"
$env:TASK_MODE = "inline"
$env:REDIS_URL = "redis://127.0.0.1:1/0"
$env:CELERY_BROKER_URL = "redis://127.0.0.1:1/0"
$env:CELERY_RESULT_BACKEND = "redis://127.0.0.1:1/1"
$env:JWT_SECRET = "local-test-only-not-a-production-secret"
$env:TOKEN_ENCRYPTION_KEY = "local-test-only-not-a-production-key"
$env:REFRESH_COOKIE_SECURE = "false"
$env:FRONTEND_ORIGINS = "http://127.0.0.1:5173,http://localhost:5173"
$env:SMS_PROVIDER = "disabled"
$env:LLM_PROVIDER = "disabled"
$env:TTS_PROVIDER = "disabled"
$env:STOCK_PROVIDER = "disabled"
$env:STORAGE_PROVIDER = "local"
$env:PUBLIC_BASE_URL = "http://127.0.0.1:$Port"
$env:WECHAT_PUBLISH_MODE = "manual"
$env:VIDEO_WORK_ROOT = $videoRoot
$env:LOCAL_MEDIA_ROOT = $mediaRoot
$env:LOCAL_TEST_PORT = $Port.ToString()
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUNBUFFERED = "1"

Push-Location $candidateRoot
try {
    & $PythonExecutable -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "Alembic migration failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}

$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $PythonExecutable
$startInfo.Arguments = '"' + (Join-Path $candidateRoot "Local-Backend-Launcher.py") + '"'
$startInfo.WorkingDirectory = $candidateRoot
$startInfo.UseShellExecute = $false
$startInfo.CreateNoWindow = $true
$process = [System.Diagnostics.Process]::Start($startInfo)

$state = [ordered]@{
    ticket = "TKT-AI-104-BE"
    candidate_root = [System.IO.Path]::GetFullPath($candidateRoot)
    python_executable = $PythonExecutable
    process_id = $process.Id
    port = $Port
    started_at_utc = [DateTime]::UtcNow.ToString("o")
}
$state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding utf8

try {
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt += 1) {
        if ($process.HasExited) {
            throw "Candidate backend exited during startup. See .local/logs."
        }
        try {
            $health = Invoke-WebRequest `
                -UseBasicParsing `
                -Uri "http://127.0.0.1:$Port/api/v1/health" `
                -TimeoutSec 2
            if ($health.StatusCode -eq 200) {
                $ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 300
        }
    }
    if (-not $ready) {
        throw "Candidate backend did not become healthy."
    }
}
catch {
    if (-not $process.HasExited) {
        Stop-Process -Id $process.Id -Force
    }
    Remove-Item -LiteralPath $statePath -ErrorAction SilentlyContinue
    throw
}

$state | ConvertTo-Json -Compress
