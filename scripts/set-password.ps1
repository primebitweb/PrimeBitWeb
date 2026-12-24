<#
  PrimeBitWeb AI Company OS - set a new password for a user.
  Also unlocks the account (after too many failed sign-ins) and signs out all its sessions.
    powershell -ExecutionPolicy Bypass -File .\scripts\set-password.ps1
#>
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

$email = (Read-Host 'Email').Trim()
if (-not $email) { Write-Host 'Email is required.' -ForegroundColor Red; exit 1 }
Push-Location $api
try { & $py -m app.cli set-password --email $email; $code = $LASTEXITCODE }
finally { Pop-Location }
exit $code
