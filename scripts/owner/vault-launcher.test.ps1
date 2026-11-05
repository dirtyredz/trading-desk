<#
.SYNOPSIS
  Plain-PowerShell test for vault-launcher.ps1 (env-file parsing and launcher shape). No vault access.

.DESCRIPTION
  Dot-sources owner-run.ps1 and vault-launcher.ps1 against a temp env-file and a fake vault-exec.mjs.
  Exit code = number of failures. Run:
    powershell -NoProfile -ExecutionPolicy Bypass -File <path>\vault-launcher.test.ps1

.PARAMETER DryRun
  Accepted for standard compliance; the test never changes anything outside the temp directory.
#>
[CmdletBinding()]
param([switch]$DryRun)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
. (Join-Path $PSScriptRoot 'owner-run.ps1')
. (Join-Path $PSScriptRoot 'vault-launcher.ps1')
$failures = 0
function Check([string]$Title, [scriptblock]$Body) {
  try { & $Body; Write-Host "PASS: $Title" -ForegroundColor Green }
  catch { $script:failures++; Write-Host "FAIL: $Title -> $($_.Exception.Message)" -ForegroundColor Red }
}
function Assert-True([bool]$Cond, [string]$Msg) { if (-not $Cond) { throw $Msg } }

$tmp = Join-Path ([IO.Path]::GetTempPath()) ('vl-test-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  Set-Content -LiteralPath (Join-Path $tmp 'vault-exec.mjs') -Value '// fake' -Encoding UTF8
  $env:ONEPASSWORD_VAULT_MCP_DIR = $tmp
  $good = Join-Path $tmp 'good.env'
  Set-Content -LiteralPath $good -Encoding UTF8 -Value @('# comment', '', 'ALPACA_API_KEY=op://Trading/Alpaca Paper/api-key', 'ALPACA_SECRET_KEY=op://Trading/Alpaca Paper/secret-key')
  Check 'references become --env arguments ending in --' {
    $l = Get-VaultExecLauncher $good
    $a = @($l.Args)
    Assert-True ($l.Exe -and (Test-Path -LiteralPath $l.Exe)) 'no node'
    Assert-True ($a[0] -eq (Join-Path $tmp 'vault-exec.mjs')) 'vault-exec path first'
    Assert-True (($a[1..4] -join '|') -eq '--env|ALPACA_API_KEY=op://Trading/Alpaca Paper/api-key|--env|ALPACA_SECRET_KEY=op://Trading/Alpaca Paper/secret-key') "args: $($a -join '|')"
    Assert-True ($a[-1] -eq '--') 'does not end with --'
  }
  Check 'a plaintext value is refused and not echoed' {
    $bad = Join-Path $tmp 'bad.env'
    Set-Content -LiteralPath $bad -Encoding UTF8 -Value 'ALPACA_API_KEY=plaintext-SECRET-123'
    try { Get-VaultExecLauncher $bad; throw 'accepted' } catch { Assert-True ($_.Exception.Message -notmatch 'SECRET-123') 'value leaked'; Assert-True ($_.Exception.Message -match 'NAME=op://') 'wrong message' }
  }
  Check 'a missing vault-exec.mjs names the path and the override variable' {
    $env:ONEPASSWORD_VAULT_MCP_DIR = Join-Path $tmp 'nope'
    try { Get-VaultExecLauncher $good; throw 'accepted' } catch { Assert-True ($_.Exception.Message -match 'ONEPASSWORD_VAULT_MCP_DIR') 'no hint' }
    $env:ONEPASSWORD_VAULT_MCP_DIR = $tmp
  }
  Check 'the vault-exec error code is read back from the log' {
    $script:LogFile = Join-Path $tmp 'run.log'
    Set-Content -LiteralPath $script:LogFile -Value @('12:00:00 vault-exec: POLICY_DENIED: this vault is not available to agents') -Encoding UTF8
    Assert-True ((Get-VaultExecFailureCode) -eq 'POLICY_DENIED') 'code not found'
    Set-Content -LiteralPath $script:LogFile -Value 'some unrelated output' -Encoding UTF8
    Assert-True ($null -eq (Get-VaultExecFailureCode)) 'false positive'
  }
} finally {
  Remove-Item Env:\ONEPASSWORD_VAULT_MCP_DIR -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "`nFailures: $failures"
exit $failures
