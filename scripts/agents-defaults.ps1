<#
  PrimeBitWeb AI Company OS - check that every AI employee has its default tools, permissions and memory.
  A database update only fills the defaults when nobody had changed the employee yet, so an employee that
  was edited earlier (status, tools...) can miss them.
    powershell -ExecutionPolicy Bypass -File .\scripts\agents-defaults.ps1          # show the differences only
    powershell -ExecutionPolicy Bypass -File .\scripts\agents-defaults.ps1 -Apply   # restore the defaults
  -Apply keeps each employee's status, model and instructions, and is recorded in the activity log.
#>
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

$cliArgs = @('-m', 'app.cli', 'agents-defaults')
if ($Apply) { $cliArgs += '--apply' }
Push-Location $api
try { & $py @cliArgs; $code = $LASTEXITCODE }
finally { Pop-Location }
if ($code -eq 0 -and $Apply) { Write-Host 'AI employees: defaults restored.' -ForegroundColor Green }
elseif ($code -eq 0) { Write-Host 'AI employees: all match their defaults.' -ForegroundColor Green }
elseif ($code -eq 3) { Write-Host 'Some AI employees differ from their defaults (see above). Run with -Apply to restore them.' -ForegroundColor Yellow }
else { Write-Host 'The check failed: see the message above.' -ForegroundColor Red }
exit $code
