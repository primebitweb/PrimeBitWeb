<#
  PrimeBitWeb AI Company OS - add the starting services and packages to the catalog.
  The list is database/seeds/services.json (packages from primebitweb.github.io with suggested prices in EGP, SAR and USD;
  the pricing rules are in docs/pricing-guide.md).
    powershell -ExecutionPolicy Bypass -File .\scripts\services-import.ps1
  Only services whose name is not in the catalog are added: what you already edited is left as it is.
  Each added service is recorded in the activity log. Change prices afterwards at http://localhost:3000/services
#>
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

Push-Location $api
try { & $py -m app.cli services-import; $code = $LASTEXITCODE }
finally { Pop-Location }
if ($code -eq 0) { Write-Host 'Done. Review and edit the prices at http://localhost:3000/services' -ForegroundColor Green }
else { Write-Host 'The import failed: see the message above.' -ForegroundColor Red }
exit $code
