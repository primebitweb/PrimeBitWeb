<#
  PrimeBitWeb AI Company OS - try the lead source (Phase 13.1): count one city's businesses in Overture Maps' open
  places data, per industry, with and without their own website. Changes nothing in the system.
    powershell -ExecutionPolicy Bypass -File .\scripts\leads-pilot.ps1
    powershell -ExecutionPolicy Bypass -File .\scripts\leads-pilot.ps1 -City riyadh
  Cities: mansoura, cairo, giza, alexandria, tanta, zagazig, riyadh, jeddah, dammam, mecca.
  Needs the internet. The first read of a city takes a few minutes; the city is then kept in data\overture.
#>
param([string]$City = 'mansoura')
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }
Push-Location $api
try { & $py -m app.cli leads-pilot --city $City; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
