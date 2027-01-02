<#
  PrimeBitWeb AI Company OS - start the system for daily use (Phase 11.4).
  Faster and lighter than dev.ps1: the web app is built once and served ready-made, the API runs
  without auto-reload, and both listen on this PC only (127.0.0.1). Use it together with online.ps1
  to open the system from your phone.

    powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1          # build if needed, then start
    powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1 -Build   # rebuild the web app first

  The web app is rebuilt by itself when the code changed (after git pull). Opens two windows; close
  them to stop. Address: http://localhost:3000
#>
param([switch]$Build)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$web = Join-Path $root 'apps\web'

if (-not (Test-Path (Join-Path $api '.venv\Scripts\python.exe')) -or -not (Test-Path (Join-Path $web 'node_modules'))) {
  Write-Host 'Packages are not installed yet. Run first:' -ForegroundColor Yellow
  Write-Host '  powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1'
  exit 1
}
$busy = @(8000, 3000) | Where-Object { Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue }
if ($busy) {
  Write-Host "Port(s) already in use: $($busy -join ', '). Close the old windows (dev.ps1 or run.ps1) first." -ForegroundColor Yellow
  exit 1
}

# Rebuild the web app when asked, when it was never built, or when the code changed since the last build.
$stamp = Join-Path $web '.next\pbw-commit.txt'
$commit = ''
try { $commit = (git -C $root rev-parse HEAD 2>$null) } catch { $commit = '' }
$built = if (Test-Path $stamp) { (Get-Content $stamp -Raw).Trim() } else { '' }
if ($Build -or -not (Test-Path (Join-Path $web '.next\BUILD_ID')) -or ($commit -and $commit -ne $built)) {
  Write-Host 'Building the web app (takes a minute or two)...' -ForegroundColor Cyan
  Push-Location $web
  try { npm run build; $code = $LASTEXITCODE } finally { Pop-Location }
  if ($code -ne 0) { Write-Host 'The build failed: see the messages above.' -ForegroundColor Red; exit 1 }
  if ($commit) { Set-Content -Path $stamp -Value $commit -Encoding ascii }
}

# Phase 14: a backup of the database at most once a day, by itself (backups\). A problem here never stops the start.
try {
  & (Join-Path $PSScriptRoot 'backup.ps1') -IfOlderThanHours 20 -Quiet
  if ($LASTEXITCODE -ne 0) { Write-Host 'The daily backup did not work (see above). The system starts anyway; run scripts\backup.ps1 to see why.' -ForegroundColor Yellow }
} catch { Write-Host "The daily backup did not work: $($_.Exception.Message)" -ForegroundColor Yellow }

$cmd = "`$host.UI.RawUI.WindowTitle='PrimeBitWeb API :8000'; Set-Location '$api'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd
$cmd = "`$host.UI.RawUI.WindowTitle='PrimeBitWeb Web :3000'; Set-Location '$web'; npx next start -H 127.0.0.1 -p 3000"
Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd

Write-Host ''
Write-Host 'Starting...' -ForegroundColor Green
Write-Host '  On this PC:  http://localhost:3000'
Write-Host '  From phone:  run .\scripts\online.ps1 (Tailscale), then open the https address it prints.'
