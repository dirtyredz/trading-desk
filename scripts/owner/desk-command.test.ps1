<#
.SYNOPSIS
  Plain-PowerShell test for desk-command.ps1 (Invoke-DeskCommand) through the real wrappers. No broker, no vault.

.DESCRIPTION
  Runs wrappers as child processes with a fake `uv` first on PATH that only echoes its arguments, and
  asserts exit codes, the final OK/FAILED line and the child command line. Exit code = number of failures.
    powershell -NoProfile -ExecutionPolicy Bypass -File <path>\desk-command.test.ps1

.PARAMETER DryRun
  Accepted for standard compliance; the test never changes anything outside the temp directory.
#>
[CmdletBinding()]
param([switch]$DryRun)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$shell = (Get-Process -Id $PID).Path
$failures = 0
$fake = Join-Path ([IO.Path]::GetTempPath()) ('dc-test-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $fake | Out-Null
Set-Content -LiteralPath (Join-Path $fake 'uv.cmd') -Value "@echo off`r`necho FAKEUV %*`r`nexit /b 0" -Encoding ASCII
$savedPath, $savedKey, $savedSecret = $env:PATH, $env:ALPACA_API_KEY, $env:ALPACA_SECRET_KEY

function Invoke-Case([string]$Title, [string]$Script, [string[]]$Arguments, [bool]$Keys, [int]$ExpectExit, [string]$ExpectText) {
  $env:PATH = $fake + ';' + $savedPath
  if ($Keys) { $env:ALPACA_API_KEY = 'fakekey1234'; $env:ALPACA_SECRET_KEY = 'fakesecret1234' }
  else { Remove-Item Env:\ALPACA_API_KEY, Env:\ALPACA_SECRET_KEY -ErrorAction SilentlyContinue }
  $file = Join-Path $PSScriptRoot $Script
  $out = @(& $shell -NoProfile -ExecutionPolicy Bypass -File $file @Arguments 2>&1 | ForEach-Object { [string]$_ })
  $code = $LASTEXITCODE
  $text = $out -join "`n"
  $problems = @()
  if ($code -ne $ExpectExit) { $problems += "exit $code, expected $ExpectExit" }
  if ($text -notmatch [regex]::Escape($ExpectText)) { $problems += "missing text: $ExpectText" }
  $kind = if ($ExpectExit -eq 0) { 'OK' } else { 'FAILED' }
  if ($text -notmatch ('(?m)^{0} \(exit {1}\) log: ' -f $kind, $ExpectExit)) { $problems += "no final $kind line" }
  if ($problems.Count) { $script:failures++; Write-Host "FAIL: $Title -> $($problems -join '; ')" -ForegroundColor Red; $out | ForEach-Object { Write-Host "  $_" } }
  else { Write-Host "PASS: $Title" -ForegroundColor Green }
}

try {
  Invoke-Case 'status -DryRun needs no keys' 'Get-DeskStatus.ps1' @('-DryRun') $false 0 'would execute paper-only status'
  Invoke-Case 'close without keys is a missing prerequisite' 'Invoke-Close.ps1' @('-DryRun') $false 1 'prerequisite missing'
  Invoke-Case 'close -DryRun with keys' 'Invoke-Close.ps1' @('-DryRun') $true 0 'would execute paper-only close'
  Invoke-Case 'stop runs the child with the repo root' 'Stop-Desk.ps1' @() $false 0 'run --locked --offline python -m trading_desk.runtime.cli stop --root'
  Invoke-Case 'start -Once appends --once' 'Start-Desk.ps1' @('-Once') $true 0 'trading_desk.runtime.cli start --root'
  Invoke-Case 'paper-check passes --symbol' 'Test-PaperBroker.ps1' @('-Symbol', 'QQQ') $true 0 '--symbol QQQ'
  Invoke-Case 'paper-check -Submit forwards the attestation' 'Test-PaperBroker.ps1' @('-Submit', '-NewsId', '42', '-ConfirmNumeric', '-Category', 'guidance') $true 0 '--submit --news-id 42 --category guidance --confirm-numeric'
  Invoke-Case 'paper-check -Submit without attestation is refused' 'Test-PaperBroker.ps1' @('-DryRun', '-Submit') $true 1 'Submission requires -NewsId and -ConfirmNumeric'
  $fixture = Join-Path $PSScriptRoot '../../tests/fixtures/scenarios/synthetic-day'
  $plan = Join-Path $PSScriptRoot '../../config/morning-plan.example.json'
  Invoke-Case 'record-day forwards session and plan' 'Record-Day.ps1' @('-Session', '2026-11-09', '-Plan', $plan) $true 0 'trading_desk.runtime.cli record-day --root'
  Invoke-Case 'record-day passes --session and --once' 'Record-Day.ps1' @('-Session', '2026-11-09', '-Plan', $plan, '-Once') $true 0 '--session 2026-11-09 --plan'
  Invoke-Case 'record-day without keys is a missing prerequisite' 'Record-Day.ps1' @('-DryRun', '-Session', '2026-11-09', '-Plan', $plan) $false 1 'prerequisite missing'
  Invoke-Case 'record-day without a plan is refused' 'Record-Day.ps1' @('-DryRun', '-Session', '2026-11-09') $true 1 'Recording requires -Session'
  Invoke-Case 'record-day -Finalize forwards the capture' 'Record-Day.ps1' @('-Finalize', $fixture) $true 0 '--finalize'
  Invoke-Case 'replay needs no keys and forwards the fixture' 'Invoke-Replay.ps1' @('-Fixture', $fixture) $false 0 'trading_desk.runtime.cli replay --root'
  Invoke-Case 'replay forwards --output' 'Invoke-Replay.ps1' @('-Fixture', $fixture, '-Output', (Join-Path $fake 'out')) $false 0 '--output'
  Invoke-Case 'replay -DryRun describes only' 'Invoke-Replay.ps1' @('-DryRun', '-Fixture', $fixture) $false 0 'would execute paper-only replay'
  Invoke-Case 'replay without a fixture is refused' 'Invoke-Replay.ps1' @('-DryRun') $false 1 'Replay requires -Fixture'
  Invoke-Case 'a missing env-file is a missing prerequisite' 'Initialize-Desk.ps1' @('-DryRun', '-EnvFile', (Join-Path $fake 'none.env')) $false 1 'env-file does not exist'
} finally {
  $env:PATH, $env:ALPACA_API_KEY, $env:ALPACA_SECRET_KEY = $savedPath, $savedKey, $savedSecret
  if (-not $savedKey) { Remove-Item Env:\ALPACA_API_KEY -ErrorAction SilentlyContinue }
  if (-not $savedSecret) { Remove-Item Env:\ALPACA_SECRET_KEY -ErrorAction SilentlyContinue }
  Remove-Item -LiteralPath $fake -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "`nFailures: $failures"
exit $failures
