<#
  PrimeBitWeb AI Company OS - make the key pair for push notifications with sound (Phase 11b).
    powershell -ExecutionPolicy Bypass -File .\scripts\push-keys.ps1
  Prints VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY: put both lines in .env and restart the system (run.ps1).
  Make them once: new keys turn off the notifications on every device until each one turns them on again.
#>
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }
Push-Location $api
try { & $py -m app.cli push-keys; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
