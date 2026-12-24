<#
  PrimeBitWeb AI Company OS - create the CEO account (or another user).
    powershell -ExecutionPolicy Bypass -File .\scripts\create-admin.ps1
    powershell -ExecutionPolicy Bypass -File .\scripts\create-admin.ps1 -Role viewer   # a read-only user
  Asks for email and name, then for the password at a hidden prompt (min 12 characters).
  Needs the database ready (scripts\db-init.ps1).
#>
param([ValidateSet('ceo', 'viewer')][string]$Role = 'ceo', [ValidateSet('ar', 'en')][string]$Language = 'ar')
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

$email = (Read-Host 'Email').Trim()
$name = (Read-Host 'Full name').Trim()
if (-not $email -or -not $name) { Write-Host 'Email and name are required.' -ForegroundColor Red; exit 1 }

Push-Location $api
try { & $py -m app.cli create-user --email $email --name $name --role $Role --language $Language; $code = $LASTEXITCODE }
finally { Pop-Location }
if ($code -eq 0) { Write-Host "`nDone. Sign in at http://localhost:3000/login" -ForegroundColor Green }
exit $code
