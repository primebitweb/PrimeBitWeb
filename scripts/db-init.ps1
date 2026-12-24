<#
  PrimeBitWeb AI Company OS - create, migrate and seed the database.
  Safe to run again at any time: it never deletes data, and seeds only add what is missing.

    powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1            # create + migrate + seed
    powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1 -Status    # show schema version and row counts
    powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1 -NoSeed    # create + migrate only

  Needs PostgreSQL running and DATABASE_URL set in the root .env file (see docs\setup.md).
#>
param([switch]$Status, [switch]$NoSeed)
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy

if (-not (Test-Path $py)) {
  Write-Host 'Backend packages are not installed yet. Run first:' -ForegroundColor Yellow
  Write-Host '  powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1'
  exit 1
}
if (-not (Test-Path (Join-Path $root '.env'))) {
  Write-Host 'No .env file. Run setup.ps1 first, then set the PostgreSQL password in DATABASE_URL.' -ForegroundColor Yellow
  exit 1
}

$cliArgs = @('-m', 'app.db.init')
if ($Status) { $cliArgs += '--status' }
if ($NoSeed) { $cliArgs += '--no-seed' }

Push-Location $api
try {
  & $py @cliArgs
  $code = $LASTEXITCODE
} finally {
  Pop-Location
}
if ($code -ne 0) {
  Write-Host "`nDatabase init failed. Common causes:" -ForegroundColor Red
  Write-Host '  - PostgreSQL is not installed or not running   (Get-Service postgresql*)'
  Write-Host '  - Wrong password in DATABASE_URL in .env        (winget install sets "postgres")'
  exit $code
}
