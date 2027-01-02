<#
  PrimeBitWeb AI Company OS - check that the system can read the company inbox (Phase 15.2).
    powershell -ExecutionPolicy Bypass -File .\scripts\inbox-test.ps1
  Signs in over IMAP with the account in .env (the SMTP one unless IMAP_USERNAME / IMAP_PASSWORD are set), opens the
  inbox read-only and counts the emails of the last 14 days. It reads no email and changes nothing.
  Gmail: turn on IMAP once (Gmail > Settings > See all settings > Forwarding and POP/IMAP > Enable IMAP).
  Then put INBOX_READ=true in .env and restart run.ps1.
#>
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

Push-Location $api
try { & $py -m app.cli inbox-test; $code = $LASTEXITCODE }
finally { Pop-Location }
if ($code -eq 0) { Write-Host 'The inbox can be read.' -ForegroundColor Green }
else { Write-Host 'The inbox cannot be read yet: see the message above (docs\setup.md, section 3ad).' -ForegroundColor Red }
exit $code
