$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Get-Command python -ErrorAction Stop
& $python.Source -m uvicorn app.api_v5:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
exit $LASTEXITCODE
