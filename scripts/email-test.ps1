<#
  PrimeBitWeb AI Company OS - send a test email with the SMTP settings in .env (Phase 11.2).
    powershell -ExecutionPolicy Bypass -File .\scripts\email-test.ps1 -To you@example.com
  It sends right away and says what happened: "Sent", or the exact problem (wrong App password, blocked port...).
  Gmail: turn on 2-Step Verification, create an App password at https://myaccount.google.com/apppasswords and put
  SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, SMTP_SECURITY=starttls, SMTP_USERNAME, SMTP_PASSWORD (16 letters, no spaces) in .env.
#>
param([Parameter(Mandatory = $true)][string]$To)
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

Push-Location $api
try { & $py -m app.cli email-test --to $To; $code = $LASTEXITCODE }
finally { Pop-Location }
if ($code -eq 0) { Write-Host 'Email works.' -ForegroundColor Green }
else { Write-Host 'Email is not working yet: see the message above (docs\setup.md, section 3p).' -ForegroundColor Red }
exit $code
