# Run from PowerShell with .\Generate-Traces.ps1
[CmdletBinding()]
param([switch]$CheckOnly, [switch]$CheckAccess)

function Test-RelayLangSmithAccess($Settings) {
    $endpoint = $Settings.LANGSMITH_ENDPOINT.TrimEnd('/')
    if ($endpoint -notmatch '^https://(eu\.|apac\.|aws\.)?api\.smith\.langchain\.com$') {
        throw 'Expected a LangSmith Cloud API endpoint. Check LANGSMITH_ENDPOINT in .env.'
    }
    $headers = @{ 'X-API-Key' = $Settings.LANGSMITH_API_KEY }
    $workspace = $Settings.LANGSMITH_WORKSPACE_ID
    if ($workspace) {
        if ($workspace -as [guid]) {
            $headers['X-Tenant-Id'] = $workspace
        } else {
            throw 'LANGSMITH_WORKSPACE_ID must be the UUID from Settings > General.'
        }
    }
    Write-Host "Checking project read access at $endpoint (workspace specified: $([bool]$workspace))"
    try {
        $null = Invoke-RestMethod -Uri "$endpoint/sessions?limit=1" -Headers $headers -Method Get -MaximumRedirection 0 -TimeoutSec 15 -ErrorAction Stop
    } catch {
        $code = [int]$_.Exception.Response.StatusCode
        if ($code -in 401,403) {
            throw "LangSmith HTTP $code. Check that the API endpoint matches your account region and that the token is active with project and run access. No traces were submitted."
        }
        if ($code) { throw "LangSmith access check failed (HTTP $code). No traces were submitted." }
        throw 'Could not reach the LangSmith API. Check network access and the endpoint. No traces were submitted.'
    }
    Write-Host 'Project read access confirmed. Upload permission is checked during trace generation.'
}

$originalPath = $env:Path
Push-Location -LiteralPath $PSScriptRoot
try {
    $bin = Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin'
    if (Test-Path -LiteralPath (Join-Path $bin 'docker.exe')) {
        $env:Path = "$bin;$originalPath"
    }
    $cli = Get-Command docker.exe -CommandType Application -ErrorAction SilentlyContinue
    if (-not $cli) { throw 'Docker CLI missing. Install Docker Desktop and retry.' }
    $docker = $cli.Source
    Write-Host "Using $docker"
    & $docker compose version
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose is unavailable.' }
    & $docker compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Check compose.yaml and .env.' }
    $config = & $docker compose config --format json | ConvertFrom-Json
    $settings = $config.services.desk.environment
    if (-not $settings.LANGSMITH_API_KEY -or $settings.LANGSMITH_TRACING -ne 'true') {
        throw 'Set LANGSMITH_API_KEY and LANGSMITH_TRACING=true in .env.'
    }
    Write-Host 'Compose and LangSmith settings found.'
    if ($CheckOnly) { return }
    Test-RelayLangSmithAccess $settings
    if ($CheckAccess) { return }

    & $docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Starting Docker Desktop. Allow up to two minutes for the engine.'
        & $docker desktop start --timeout 120
        & $docker info --format '{{.ServerVersion}}' | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw 'Open Docker Desktop from Start. Resolve any startup prompts and wait for Engine running, then retry.'
        }
    }
    & $docker compose up -d --build --wait
    if ($LASTEXITCODE -ne 0) { throw 'Compose startup failed. See the build or service error above.' }
    & $docker compose exec -T desk python -m app.traces
    if ($LASTEXITCODE -ne 0) { throw 'Trace generation failed. Check the error above.' }
    Write-Host 'Open each workspace URL and use the Share menu to copy its public link.'
}
finally {
    $env:Path = $originalPath
    Pop-Location
}
