<#
  PrimeBitWeb AI Company OS - run the automated checks.
    powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
  Backend: pytest (the "database up" test is skipped if PostgreSQL is not reachable).
  Frontend: ESLint, TypeScript and a production build.
#>
$ErrorActionPreference = 'Stop'
$venvPy = if ($env:OS -eq 'Windows_NT') { 'Scripts\python.exe' } else { 'bin/python' }
$root = Split-Path -Parent $PSScriptRoot
$failed = @()

Write-Host "`n== Backend tests" -ForegroundColor Cyan
Push-Location (Join-Path $root 'apps\api')
& (Join-Path '.venv' $venvPy) -m pytest -rA
if ($LASTEXITCODE -ne 0) { $failed += 'backend tests' }
Pop-Location

Write-Host "`n== Frontend lint, types and build" -ForegroundColor Cyan
Push-Location (Join-Path $root 'apps\web')
npm run lint;          if ($LASTEXITCODE -ne 0) { $failed += 'lint' }
npx tsc --noEmit;      if ($LASTEXITCODE -ne 0) { $failed += 'typescript' }
npm run build;         if ($LASTEXITCODE -ne 0) { $failed += 'build' }
Pop-Location

if ($failed) { Write-Host "`nFAILED: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nAll checks passed." -ForegroundColor Green
