<#
  PrimeBitWeb AI Company OS - Phase 0 environment check (Windows PowerShell 5.1+)
  Read-only: installs nothing, changes nothing, never prints secret values.

  Run from the project folder:
    powershell -ExecutionPolicy Bypass -File .\scripts\check-env.ps1

  Writes the same output to .\scripts\env-report.txt so you can send it back.
#>
$ErrorActionPreference = 'SilentlyContinue'
$lines = New-Object System.Collections.Generic.List[string]
function Out([string]$s) { Write-Host $s; $lines.Add($s) | Out-Null }
function Cmd([string]$name) { return (Get-Command $name -ErrorAction SilentlyContinue) }
function Ver([string]$label, [string]$exe, [switch]$Optional) {
  if (Cmd $exe) {
    $v = [string](@(& $exe --version 2>&1) | Select-Object -First 1)
    Out ("[OK]      {0,-14} {1}" -f $label, $v)
  } elseif ($Optional) {
    Out ("[INFO]    {0,-14} not installed (optional)" -f $label)
  } else {
    Out ("[MISSING] {0,-14} not found on PATH" -f $label)
  }
}

Out "PrimeBitWeb - environment check  $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
Out "------------------------------------------------------------"

# --- system ---
$os  = Get-CimInstance Win32_OperatingSystem
$cs  = Get-CimInstance Win32_ComputerSystem
$ram = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
$freeRam = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
Out ("[INFO]    {0,-14} {1} (build {2})" -f 'Windows', $os.Caption, $os.BuildNumber)
Out ("[INFO]    {0,-14} {1} GB total, {2} GB free now" -f 'RAM', $ram, $freeRam)
$disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($env:SystemDrive)'"
Out ("[INFO]    {0,-14} {1} GB free on {2}" -f 'Disk', [math]::Round($disk.FreeSpace / 1GB, 1), $env:SystemDrive)
if (Cmd 'nvidia-smi') {
  $g = (& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>&1 | Select-Object -First 1)
  Out ("[OK]      {0,-14} {1}" -f 'NVIDIA GPU', $g)
} else { Out ("[INFO]    {0,-14} nvidia-smi not found" -f 'NVIDIA GPU') }

# --- dev tools ---
Ver 'Git'        'git'
Ver 'Python'     'python'
Ver 'py launcher' 'py' -Optional
Ver 'pip'        'pip'
Ver 'Node.js'    'node'
Ver 'npm'        'npm'
Ver 'psql'       'psql'
Ver 'Docker'     'docker' -Optional
Ver 'Ollama'     'ollama' -Optional
Ver 'GitHub CLI' 'gh' -Optional

# --- PostgreSQL service / port ---
$pgSvc = Get-Service | Where-Object { $_.Name -like 'postgresql*' }
if ($pgSvc) { $pgSvc | ForEach-Object { Out ("[OK]      {0,-14} service {1} is {2}" -f 'PostgreSQL', $_.Name, $_.Status) } }
else { Out ("[MISSING] {0,-14} no Windows service named postgresql*" -f 'PostgreSQL') }

foreach ($p in 5432, 8000, 3000, 11434) {
  $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) {
    $proc = (Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    Out ("[INFO]    {0,-14} port {1} in use by {2}" -f 'Port', $p, $proc)
  } else { Out ("[INFO]    {0,-14} port {1} free" -f 'Port', $p) }
}

# --- Ollama models (names only) ---
if (Cmd 'ollama') {
  $models = (& ollama list 2>&1 | Select-Object -Skip 1 | ForEach-Object { ($_ -split '\s+')[0] }) -join ', '
  if ($models) { Out ("[INFO]    {0,-14} {1}" -f 'Ollama models', $models) } else { Out ("[INFO]    {0,-14} none pulled" -f 'Ollama models') }
}

# --- AI provider settings: names only, values are NEVER printed ---
$keys = Get-ChildItem Env: | Where-Object { $_.Name -match 'FREELLM|LLM_|OPENAI|OLLAMA|ANTHROPIC|GROQ|OPENROUTER|GEMINI|API_KEY|BASE_URL' } | Select-Object -ExpandProperty Name
if ($keys) { Out ("[INFO]    {0,-14} variables set (values hidden): {1}" -f 'AI env vars', ($keys -join ', ')) }
else { Out ("[INFO]    {0,-14} no AI-provider environment variables found" -f 'AI env vars') }
if (Test-Path '.env') {
  $envNames = Get-Content '.env' | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=' } | ForEach-Object { ($_ -split '=')[0].Trim() }
  Out ("[INFO]    {0,-14} .env present, keys (values hidden): {1}" -f '.env', ($envNames -join ', '))
} else { Out ("[INFO]    {0,-14} no .env in this folder" -f '.env') }

# --- GitHub connectivity ---
if (Cmd 'git') {
  $all = @(& git ls-remote https://github.com/primebitweb/PrimeBitWeb.git HEAD 2>&1)
  $code = $LASTEXITCODE
  $r = [string]($all | Select-Object -First 1)
  if ($code -eq 0) { Out ("[OK]      {0,-14} repository readable ({1})" -f 'GitHub read', ($r -split '\s+')[0].Substring(0,7)) }
  else { Out ("[FAIL]    {0,-14} {1}" -f 'GitHub read', $r) }
  $inside = (& git rev-parse --is-inside-work-tree 2>$null)
  if ($inside -eq 'true') {
    Out ("[INFO]    {0,-14} branch {1}, remote {2}" -f 'Local repo', (& git branch --show-current), (& git remote get-url origin))
    $dirty = (& git status --porcelain | Measure-Object).Count
    Out ("[INFO]    {0,-14} {1} uncommitted change(s)" -f 'Local repo', $dirty)
  } else { Out ("[INFO]    {0,-14} this folder is not a git clone" -f 'Local repo') }
}

Out "------------------------------------------------------------"
Out "Done. Send scripts\env-report.txt back (it contains no secret values)."
$lines | Set-Content -Encoding UTF8 (Join-Path $PSScriptRoot 'env-report.txt')
