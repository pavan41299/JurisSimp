# Starts JurisSimplify on this computer only. Press Ctrl+C to stop it.
$ErrorActionPreference = 'Stop'
$backend = Join-Path $PSScriptRoot 'backend'

try {
    Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 3 | Out-Null
} catch {
    Write-Warning 'Ollama is not running. Open Ollama before you simplify a judgment.'
}

Write-Host ''
Write-Host '  Open: http://127.0.0.1:8000'
Write-Host ''

Set-Location $backend
# Keep one worker process. See app/worker.py.
& "$backend\.venv\Scripts\python.exe" -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
