<#
.SYNOPSIS
  paper-check for the paper-only trading desk.
.DESCRIPTION
  Runs from any working directory using the unchanged owner-run 1.0.0 harness.
  Logs under .tmp/owner-runs and ends with OK/FAILED. No secrets enter arguments.
  Exit 1 means missing prerequisite; exit 2 means the child failed.
.PARAMETER DryRun
  Validate local prerequisites and describe the command; no broker access.
.PARAMETER EnvFile
  Optional file of NAME=op://... 1Password references, resolved by the vault broker (no prompt); expected item: Trading/Alpaca Paper.
.PARAMETER Submit
  Paper connectivity only: opt in to a diagnostic order and foreground supervision.
.PARAMETER NewsId
  Real primary Benzinga news ID from the past 24 hours.
.PARAMETER Category
  Owner-attested numeric news category (earnings, guidance or analyst).
.PARAMETER ConfirmNumeric
  Attest that the primary article contains the qualifying hard numbers.
.PARAMETER Symbol
  Symbol to inspect or submit (must be in the owner universe).
.PARAMETER Once
  Start only: perform one recovery cycle then exit.
#>
[CmdletBinding()]
param(
  [switch]$DryRun,
  [string]$EnvFile = '',
  [switch]$Submit,
  [string]$NewsId = '',
  [ValidateSet('earnings','guidance','analyst')][string]$Category = 'earnings',
  [switch]$ConfirmNumeric,
  [string]$Symbol = 'SPY',
  [switch]$Once
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
. (Join-Path $PSScriptRoot 'vault-launcher.ps1')
Initialize-OwnerRun 'Test-PaperBroker'
try {
  $uv = Find-Tool 'uv'
  if (-not $uv) { Complete-OwnerRun 1 'uv was not found on PATH.' }
  $command = 'paper-check'
  $needsKeys = $command -in @('start','reset-kill','close','paper-check')
  foreach ($secret in @($env:ALPACA_API_KEY, $env:ALPACA_SECRET_KEY)) {
    if ($secret) { Add-LogSecret $secret }
  }
  $launcher = $null
  if ($EnvFile) {
    if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
      Complete-OwnerRun 1 '1Password reference env-file does not exist.'
    }
    $EnvFile = (Resolve-Path -LiteralPath $EnvFile).Path
    try { $launcher = Get-VaultExecLauncher $EnvFile } catch { Complete-OwnerRun 1 "vault broker launcher unavailable: $($_.Exception.Message)" }
  } elseif ($needsKeys -and (-not $env:ALPACA_API_KEY -or -not $env:ALPACA_SECRET_KEY -or
       $env:ALPACA_API_KEY.StartsWith('op://') -or $env:ALPACA_SECRET_KEY.StartsWith('op://'))) {
    Complete-OwnerRun 1 'prerequisite missing (Alpaca paper keys); pass -EnvFile with Trading/Alpaca Paper references (resolved by the vault broker).'
  }
  $child = @('run','--locked','--offline','python','-m','trading_desk.cli',$command,'--root',$script:RepoRoot)
  if ($Once) { $child += '--once' }
  if ($command -eq 'paper-check') {
    $child += @('--symbol',$Symbol)
    if ($Submit) {
      if (-not $NewsId -or -not $ConfirmNumeric) {
        Complete-OwnerRun 1 'Submission requires -NewsId and -ConfirmNumeric after reviewing the real primary article.'
      }
      $child += @('--submit','--news-id',$NewsId,'--category',$Category,'--confirm-numeric')
    }
  }
  if ($DryRun) {
    Write-Log "DRY RUN: would execute paper-only $command from $script:RepoRoot; no broker calls."
  } else {
    if ($EnvFile) {
      $code = Invoke-Native $launcher.Exe ($launcher.Args+@($uv)+$child) $script:RepoRoot
    } else {
      $code = Invoke-Native $uv $child $script:RepoRoot
    }
    if ($code -ne 0) {
      $vaultCode = if ($EnvFile) { Get-VaultExecFailureCode } else { $null }
      if ($vaultCode) { Complete-OwnerRun 1 "Vault broker error $vaultCode (POLICY_DENIED: the agent service account does not cover the Trading vault yet; BROKER_UNAVAILABLE/CREDENTIAL_*: broker not provisioned)." }
      Complete-OwnerRun 2 "Paper desk command failed (exit $code)."
    }
  }
  Complete-OwnerRun 0
} catch {
  Complete-OwnerRun 2 'Owner step failed; check local prerequisites. Exception detail suppressed to protect secrets.'
}
