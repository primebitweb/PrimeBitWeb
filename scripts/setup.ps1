<#
  PrimeBitWeb AI Company OS - one-time setup (Windows PowerShell 5.1+).
  Creates the Python virtual environment, installs backend and frontend packages,
  and creates .env files from the examples if they do not exist yet.

  Run from the project folder:
    powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "ERROR: $t" -ForegroundColor Red; exit 1 }

# --- Python 3.11+ ---
Step 'Checking Python (3.11 or newer)'
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $py = @('py', '-3') }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $py = @('python') }
else { Fail 'Python not found. Install it with:  winget install Python.Python.3.12  then open a new PowerShell window.' }
$pyExe = $py[0]; $pyArgs = @($py | Select-Object -Skip 1)
$ver = & $pyExe @pyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]'3.11') { Fail "Python $ver found, 3.11+ needed. Install: winget install Python.Python.3.12" }
Write-Host "Python $ver"

# --- Node 20.9+ ---
Step 'Checking Node.js (20.9 or newer)'
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Fail 'Node.js not found. Install it with:  winget install OpenJS.NodeJS.LTS  then open a new PowerShell window.' }
$nodeVer = (node --version).TrimStart('v')
if ([version]$nodeVer -lt [version]'20.9.0') { Fail "Node $nodeVer found, 20.9+ needed. Install: winget install OpenJS.NodeJS.LTS" }
Write-Host "Node $nodeVer"

# --- backend ---
Step 'Backend: virtual environment and packages'
$venv = Join-Path $root 'apps\api\.venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) { & $pyExe @pyArgs -m venv $venv }
$vpy = Join-Path $venv 'Scripts\python.exe'
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r (Join-Path $root 'apps\api\requirements-dev.txt') --quiet
if ($LASTEXITCODE -ne 0) { Fail 'pip install failed (see messages above).' }
Write-Host 'Backend packages installed.'

# --- frontend ---
Step 'Frontend: npm packages'
Push-Location (Join-Path $root 'apps\web')
npm ci --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { Pop-Location; Fail 'npm ci failed (see messages above).' }
Pop-Location
Write-Host 'Frontend packages installed.'

# --- env files ---
Step 'Environment files'
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env'; Write-Host 'Created .env  -> edit DATABASE_URL password when PostgreSQL is installed.' }
else { Write-Host '.env already exists (left unchanged).' }
$webEnv = 'apps\web\.env.local'
if (-not (Test-Path $webEnv)) { Copy-Item 'apps\web\.env.example' $webEnv; Write-Host "Created $webEnv" }
else { Write-Host "$webEnv already exists (left unchanged)." }

Write-Host "`nSetup complete. Start the app with:" -ForegroundColor Green
Write-Host '  powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1'
