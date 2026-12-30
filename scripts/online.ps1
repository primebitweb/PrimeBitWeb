<#
  PrimeBitWeb AI Company OS - open the system from your phone and receive the website form (Phase 11.4).
  Uses Tailscale (free for personal use, https://tailscale.com/download). Nothing here needs a domain.

    powershell -ExecutionPolicy Bypass -File .\scripts\online.ps1           # turn on (same as -Action start)
    powershell -ExecutionPolicy Bypass -File .\scripts\online.ps1 -Action status
    powershell -ExecutionPolicy Bypass -File .\scripts\online.ps1 -Action stop
    powershell -ExecutionPolicy Bypass -File .\scripts\online.ps1 -Action key    # print a new random INTAKE_KEY

  start:
    - PRIVATE: the whole system at https://<this-pc>.<tailnet>.ts.net - only devices signed in to YOUR
      Tailscale account (your PC and phone) can open it.          (tailscale serve, port 443)
    - PUBLIC: only the website form at https://<this-pc>.<tailnet>.ts.net:8443/intake - when INTAKE_KEY
      is set in .env. Nothing else of the system is public.        (tailscale funnel, port 8443)
  Both keep working after a restart of the PC (--bg). The system itself must be running (run.ps1).
  The first time, Tailscale may print a link to turn on HTTPS or Funnel for your account: open it,
  press the button, then run this script again.
#>
param([ValidateSet('start', 'stop', 'status', 'key')][string]$Action = 'start')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

if ($Action -eq 'key') {
  $bytes = New-Object byte[] 24
  $rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider
  $rng.GetBytes($bytes)
  $key = ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
  Write-Host 'Put this line in .env (then restart the system):' -ForegroundColor Cyan
  Write-Host "INTAKE_KEY=$key"
  exit 0
}

$ts = (Get-Command tailscale -ErrorAction SilentlyContinue).Source
if (-not $ts) { $ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe' }
if (-not (Test-Path $ts)) {
  Write-Host 'Tailscale is not installed. Download it from https://tailscale.com/download/windows, sign in, then run this again.' -ForegroundColor Yellow
  exit 1
}

function EnvValue([string]$name) {
  $file = Join-Path $root '.env'
  if (-not (Test-Path $file)) { return '' }
  $line = Get-Content $file | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -Last 1
  if (-not $line) { return '' }
  return ($line -replace "^\s*$name\s*=\s*", '').Trim().Trim('"').Trim("'")
}

$state = & $ts status --json 2>$null | Out-String | ConvertFrom-Json
if (-not $state -or $state.BackendState -ne 'Running') {
  Write-Host 'Tailscale is not connected. Open Tailscale from the taskbar and sign in, then run this again.' -ForegroundColor Yellow
  exit 1
}
$dns = ([string]$state.Self.DNSName).TrimEnd('.')
$appUrl = "https://$dns"
$formUrl = "https://${dns}:8443/intake"

if ($Action -eq 'stop') {
  & $ts serve --https=443 off 2>$null
  & $ts funnel --https=8443 --set-path=/intake off 2>$null
  Write-Host 'Outside access is off. The system still works on this PC: http://localhost:3000' -ForegroundColor Green
  exit 0
}

if ($Action -eq 'status') {
  & $ts serve status
  & $ts funnel status
  Write-Host ''
  Write-Host "System (private):   $appUrl"
  Write-Host "Website form:       $formUrl/website"
  Write-Host "Check from a phone on mobile data (Wi-Fi off): $formUrl/ping  -> {""ok"":true,""enabled"":true}"
  exit 0
}

# start
$notRunning = @(8000, 3000) | Where-Object { -not (Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue) }
if ($notRunning) { Write-Host "Note: nothing listens on port(s) $($notRunning -join ', ') yet. Start the system with .\scripts\run.ps1" -ForegroundColor Yellow }

Write-Host 'Private address for your devices (tailscale serve)...' -ForegroundColor Cyan
& $ts serve --bg --https=443 http://127.0.0.1:3000
if ($LASTEXITCODE -ne 0) { Write-Host 'Tailscale refused: see the message above (HTTPS certificates may need turning on).' -ForegroundColor Red; exit 1 }

$key = EnvValue 'INTAKE_KEY'
if ($key.Length -ge 16) {
  Write-Host 'Public website form (tailscale funnel)...' -ForegroundColor Cyan
  & $ts funnel --bg --https=8443 --set-path=/intake http://127.0.0.1:8000/api/v1/intake
  if ($LASTEXITCODE -ne 0) { Write-Host 'Tailscale refused the public form: see the message above (Funnel may need turning on).' -ForegroundColor Red; exit 1 }
} else {
  Write-Host 'Website form not opened: INTAKE_KEY in .env is empty or shorter than 16 characters (make one with -Action key).' -ForegroundColor Yellow
}

Write-Host ''
Write-Host 'Done.' -ForegroundColor Green
Write-Host "  System (your devices only): $appUrl"
if ($key.Length -ge 16) { Write-Host "  Website form (public):      $formUrl/website" }
$current = (EnvValue 'APP_URL').TrimEnd('/')
if ($current -ne $appUrl) {
  Write-Host ''
  Write-Host "Set this in .env, then restart the system (close its windows and run run.ps1 again):" -ForegroundColor Yellow
  Write-Host "  APP_URL=$appUrl"
}
