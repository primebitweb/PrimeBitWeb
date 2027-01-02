<#
  PrimeBitWeb AI Company OS - back up the database (Phase 14).
    powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1            # one backup now
    powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1 -Keep 30   # keep the newest 30 (default 14)
  Writes backups\primebitweb-<date>-<time>.dump (PostgreSQL's pg_dump, checked after writing).
  run.ps1 also makes one by itself when the last one is older than a day.
  Only the database is backed up: keep a copy of the .env file somewhere safe too (it holds your passwords
  and keys). Copy the backups folder to another disk or cloud drive now and then.
#>
param([int]$Keep = 14, [double]$IfOlderThanHours = 0, [switch]$Quiet)
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }
$cliArgs = @('-m', 'app.cli', 'backup', '--keep', $Keep, '--if-older-than-hours', $IfOlderThanHours)
if ($Quiet) { $cliArgs += '--quiet' }
Push-Location $api
try { & $py @cliArgs; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
