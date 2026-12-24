<#
  PrimeBitWeb AI Company OS - start backend and frontend for local development.
  Opens two PowerShell windows (close them, or press Ctrl+C in each, to stop).

    powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1          # both
    powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 -Only api
    powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 -Only web
#>
param([ValidateSet('all', 'api', 'web')][string]$Only = 'all')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$web = Join-Path $root 'apps\web'

if (-not (Test-Path (Join-Path $api '.venv\Scripts\python.exe')) -or -not (Test-Path (Join-Path $web 'node_modules'))) {
  Write-Host 'Packages are not installed yet. Run first:' -ForegroundColor Yellow
  Write-Host '  powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1'
  exit 1
}

$busy = @(8000, 3000) | Where-Object { Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue }
if ($busy) { Write-Host "Port(s) already in use: $($busy -join ', '). Close the old windows first." -ForegroundColor Yellow }

if ($Only -in 'all', 'api') {
  $cmd = "`$host.UI.RawUI.WindowTitle='PrimeBitWeb API :8000'; Set-Location '$api'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
  Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd
}
if ($Only -in 'all', 'web') {
  $cmd = "`$host.UI.RawUI.WindowTitle='PrimeBitWeb Web :3000'; Set-Location '$web'; npm run dev"
  Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd
}

Write-Host ''
Write-Host 'Starting...' -ForegroundColor Green
if ($Only -in 'all', 'web') { Write-Host '  App:      http://localhost:3000' }
if ($Only -in 'all', 'api') {
  Write-Host '  API docs: http://localhost:8000/api/docs'
  Write-Host '  Health:   http://localhost:8000/api/v1/health'
}
