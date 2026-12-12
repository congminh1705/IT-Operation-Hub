param(
    [ValidateSet('up', 'status', 'down')]
    [string]$Action = 'up',
    [switch]$BackendOnly
)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $revision = git rev-parse HEAD
    if ($LASTEXITCODE) { throw 'Cannot identify the local Git revision.' }
    function Invoke-LocalCompose {
        & wsl.exe -d Ubuntu -- env "ITOH_ARTIFACT=$revision" docker compose --env-file src/backend/.env -f src/backend/compose.local.yaml @args
        if ($LASTEXITCODE) { throw 'Local Compose command failed. Check Docker in WSL Ubuntu.' }
    }
    if ($Action -eq 'down') {
        Invoke-LocalCompose down
        return
    }
    if ($Action -eq 'status') {
        Invoke-LocalCompose ps -a
        Invoke-LocalCompose exec -T worker python -m app.workers.health
        if (!$BackendOnly) {
            (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3000/login -TimeoutSec 15).StatusCode
        }
        return
    }
    & python tools/local_env.py
    if ($LASTEXITCODE) { throw 'Cannot initialize local configuration.' }
    Invoke-LocalCompose build api
    Invoke-LocalCompose up -d --no-build --wait --wait-timeout 150
    # WSL can idle out even with a running Docker service.
    $waiter = Start-Process -FilePath wsl.exe -WindowStyle Hidden -PassThru -ArgumentList '-d Ubuntu -- docker wait itoh-local-api-1'
    if ($BackendOnly) { return }
    Set-Location src/frontend
    if (!(Test-Path node_modules/next/dist/bin/next)) {
        & pnpm.cmd install --frozen-lockfile
        if ($LASTEXITCODE) { throw 'Cannot install frontend dependencies.' }
    }
    Write-Host 'http://127.0.0.1:3000/login - Ctrl+C stops Next.js. Use tools/local.ps1 down to stop Docker.'
    & node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3000
    if ($LASTEXITCODE) { throw 'Next.js exited with an error.' }
} finally {
    Pop-Location
}
