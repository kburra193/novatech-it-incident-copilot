# Starts the API (127.0.0.1:8001) and the web app (127.0.0.1:5174). Ctrl+C stops both.
# First run creates the virtual environment, installs dependencies, loads synthetic data, writes a
# random JWT_SECRET to .env and creates development users with random passwords.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

function Assert-Ok($step) { if ($LASTEXITCODE -ne 0) { throw "$step failed (exit $LASTEXITCODE)" } }

foreach ($port in 8001, 5174) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use. Stop that process first."
    }
}
if (-not (Test-Path $python)) {
    py -3.12 -m venv (Join-Path $root '.venv'); Assert-Ok 'Creating the virtual environment'
}
& $python -m pip install -q --disable-pip-version-check -r (Join-Path $root 'backend\requirements-dev.txt'); Assert-Ok 'pip install'
if (-not (Test-Path (Join-Path $root 'frontend\node_modules'))) {
    npm --prefix (Join-Path $root 'frontend') ci --no-audit --no-fund; Assert-Ok 'npm ci'
}

Set-Location (Join-Path $root 'backend')
& $python -m app.init_env; Assert-Ok 'Creating the signing secret'
& $python -m alembic upgrade head; Assert-Ok 'Database migration'
& $python -m app.seed; Assert-Ok 'Seeding'
& $python -m app.seed_users; Assert-Ok 'Creating development users'
& $python -m app.ml.train; Assert-Ok 'Training the classification model'
& $python -m app.knowledge.index; Assert-Ok 'Indexing the knowledge base'

$api = Start-Process $python -ArgumentList '-m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8001 --no-access-log' -NoNewWindow -PassThru
try {
    $ready = $false
    foreach ($attempt in 1..60) {
        try { Invoke-RestMethod 'http://127.0.0.1:8001/api/v1/health/ready' | Out-Null; $ready = $true; break }
        catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ready) { throw 'The API did not become ready.' }
    Write-Host 'Open http://127.0.0.1:5174'
    npm --prefix (Join-Path $root 'frontend') run dev
}
finally {
    # The venv launcher starts a child interpreter, so stop the whole tree.
    if (-not $api.HasExited) { taskkill /PID $api.Id /T /F | Out-Null }
    Set-Location $root
}
