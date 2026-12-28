<#
  PrimeBitWeb AI Company OS - send ONE real request to the AI provider set in .env and show the answer.
  Same check as "Test connection" on http://localhost:3000/ai; it is recorded in the AI execution log.
    powershell -ExecutionPolicy Bypass -File .\scripts\ai-test.ps1
    powershell -ExecutionPolicy Bypass -File .\scripts\ai-test.ps1 -Model groq/llama-3.3-70b-versatile
  Needs: AI_PROVIDER, AI_API_KEY (and AI_MODEL) in .env, FreeLLMAPI running, database initialised (db-init.ps1).
#>
param([string]$Model = '')
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$api = Join-Path $root 'apps\api'
$py = Join-Path (Join-Path $api '.venv') $venvPy
if (-not (Test-Path $py)) { Write-Host 'Run scripts\setup.ps1 first.' -ForegroundColor Yellow; exit 1 }

$cliArgs = @('-m', 'app.cli', 'ai-test')
if ($Model) { $cliArgs += @('--model', $Model) }
Push-Location $api
try { & $py @cliArgs; $code = $LASTEXITCODE }
finally { Pop-Location }
if ($code -eq 0) { Write-Host 'AI provider: OK' -ForegroundColor Green }
elseif ($code -eq 2) { Write-Host 'AI provider is not set up yet: see docs\setup.md, section 3d.' -ForegroundColor Yellow }
else { Write-Host 'AI test failed: read the line starting with FAILED above (docs\setup.md, Troubleshooting).' -ForegroundColor Red }
exit $code
