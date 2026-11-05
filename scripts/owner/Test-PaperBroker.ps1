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
#>
[CmdletBinding()]
param(
  [switch]$DryRun,
  [string]$EnvFile = '',
  [switch]$Submit,
  [string]$NewsId = '',
  [ValidateSet('earnings','guidance','analyst')][string]$Category = 'earnings',
  [switch]$ConfirmNumeric,
  [string]$Symbol = 'SPY'
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
. (Join-Path $PSScriptRoot 'desk-command.ps1')
Invoke-DeskCommand -Name 'Test-PaperBroker' -Command 'paper-check' -NeedsKeys -ExtraArgs {
  '--symbol'; $Symbol
  if ($Submit) {
    if (-not $NewsId -or -not $ConfirmNumeric) {
      Complete-OwnerRun 1 'Submission requires -NewsId and -ConfirmNumeric after reviewing the real primary article.'
    }
    '--submit'; '--news-id'; $NewsId; '--category'; $Category; '--confirm-numeric'
  }
} -EnvFile $EnvFile -DryRun:$DryRun
