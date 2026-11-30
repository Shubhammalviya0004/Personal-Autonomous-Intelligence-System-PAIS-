param([ValidateSet('backend','frontend')][string]$Service='backend')
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if ($Service -eq 'backend') {
    $env:PYTHONPATH='backend'
    & .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
} else {
    Set-Location -LiteralPath frontend
    npm run dev
}
