param([ValidateSet('backend','frontend')][string]$Service='backend')
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if ($Service -eq 'backend') {
    $runningApi = $null
    try {
        $runningApi = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/openapi.json' -TimeoutSec 2
    } catch {
        # No healthy API is available yet; proceed with normal foreground startup.
    }
    if ($null -ne $runningApi) {
        if ($runningApi.info.title -eq 'PAIS') {
            Write-Output 'PAIS backend is already running at http://127.0.0.1:8001. Open http://localhost:5173.'
            return
        }
        throw 'Port 8001 is serving another application. Stop that application before starting PAIS.'
    }
    $env:PYTHONPATH='backend'
    & .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --workers 1 --no-proxy-headers
} else {
    Set-Location -LiteralPath frontend
    npm run dev
}
