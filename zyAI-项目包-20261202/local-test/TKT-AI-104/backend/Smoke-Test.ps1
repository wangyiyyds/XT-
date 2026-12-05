param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 18081,
    [string]$PythonExecutable = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$candidateRoot = $PSScriptRoot
$evidenceDirectory = Join-Path $candidateRoot "evidence"
$evidencePath = Join-Path $evidenceDirectory "smoke-result.json"
$startScript = Join-Path $candidateRoot "Start-Backend.ps1"
$stopScript = Join-Path $candidateRoot "Stop-Backend.ps1"
$route = "/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff"
$healthStatus = $null
$openApiStatus = $null
$unauthenticatedStatus = $null
$routePresent = $false
$failure = $null
$listenerClosed = $false

New-Item -ItemType Directory -Path $evidenceDirectory -Force | Out-Null

try {
    & $startScript -Port $Port -PythonExecutable $PythonExecutable

    $healthResponse = Invoke-WebRequest `
        -UseBasicParsing `
        -Uri "http://127.0.0.1:$Port/api/v1/health" `
        -TimeoutSec 5
    $healthStatus = [int]$healthResponse.StatusCode
    $health = $healthResponse.Content | ConvertFrom-Json
    if ($healthStatus -ne 200 -or $health.status -ne "ok") {
        throw "Health check did not return HTTP 200 with status=ok."
    }

    $openApiResponse = Invoke-WebRequest `
        -UseBasicParsing `
        -Uri "http://127.0.0.1:$Port/openapi.json" `
        -TimeoutSec 5
    $openApiStatus = [int]$openApiResponse.StatusCode
    $openApi = $openApiResponse.Content | ConvertFrom-Json
    $routePresent = $openApi.paths.PSObject.Properties.Name -contains $route
    if ($openApiStatus -ne 200 -or -not $routePresent) {
        throw "OpenAPI smoke did not expose the frozen script handoff route."
    }

    try {
        $response = Invoke-WebRequest `
            -UseBasicParsing `
            -Uri "http://127.0.0.1:$Port/api/v1/topics" `
            -TimeoutSec 5
        $unauthenticatedStatus = [int]$response.StatusCode
    }
    catch {
        if ($null -eq $_.Exception.Response) {
            throw
        }
        $unauthenticatedStatus = [int]$_.Exception.Response.StatusCode
    }
    if ($unauthenticatedStatus -ne 401) {
        throw "Unauthenticated API smoke expected HTTP 401."
    }
}
catch {
    $failure = $_.Exception.Message
}
finally {
    if (Test-Path -LiteralPath $stopScript) {
        try {
            & $stopScript
        }
        catch {
            if ($null -eq $failure) {
                $failure = "Stop failed: $($_.Exception.Message)"
            }
        }
    }

    Start-Sleep -Milliseconds 300
    $probe = [System.Net.Sockets.TcpClient]::new()
    try {
        $connect = $probe.BeginConnect("127.0.0.1", $Port, $null, $null)
        $connected = $connect.AsyncWaitHandle.WaitOne(500) -and $probe.Connected
        $listenerClosed = -not $connected
    }
    finally {
        $probe.Dispose()
    }
    if (-not $listenerClosed -and $null -eq $failure) {
        $failure = "Candidate listener remained open after stop."
    }
}

$evidence = [ordered]@{
    ticket = "TKT-AI-104-BE"
    tested_at_utc = [DateTime]::UtcNow.ToString("o")
    base_url = "http://127.0.0.1:$Port"
    database = ".local/tkt-ai-104.db"
    health_status = $healthStatus
    openapi_status = $openApiStatus
    script_handoff_route_present = $routePresent
    unauthenticated_topics_status = $unauthenticatedStatus
    listener_closed_after_test = $listenerClosed
    passed = ($null -eq $failure)
    failure = $failure
}
$evidence | ConvertTo-Json | Set-Content -LiteralPath $evidencePath -Encoding utf8

if ($null -ne $failure) {
    throw $failure
}

$evidence | ConvertTo-Json -Compress
