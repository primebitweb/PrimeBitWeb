<#
  PrimeBitWeb AI Company OS - restore the database from a backup (Phase 14).
    powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1                          # the newest backup
    powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -File backups\primebitweb-20270102-140000.dump
  REPLACES everything in the database with the backup. Close the run.ps1 / dev.ps1 windows first.
  Asks you to type RESTORE; makes a backup of the current data first (backups\...-before-restore.dump);
  then updates the database to this version of the system.
#>
param([string]$File = '', [switch]$Yes)
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }
$cliArgs = @('-m', 'app.cli', 'restore')
if ($File) {
  if (-not (Test-Path -LiteralPath $File -PathType Leaf)) { Write-Host "No such file: $File" -ForegroundColor Red; exit 1 }
  $cliArgs += @('--file', (Resolve-Path -LiteralPath $File).Path)
}
if ($Yes) { $cliArgs += '--yes' }
Push-Location $api
try { & $py @cliArgs; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
