<#
.SYNOPSIS
  start for the paper-only trading desk.
.DESCRIPTION
  Runs from any working directory using the unchanged owner-run 1.0.0 harness.
  Logs under .tmp/owner-runs and ends with OK/FAILED. No secrets enter arguments.
  Exit 1 means missing prerequisite; exit 2 means the child failed.
.PARAMETER DryRun
  Validate local prerequisites and describe the command; no broker access.
.PARAMETER EnvFile
  Optional file of NAME=op://... 1Password references, resolved by the vault broker (no prompt); expected item: Trading/Alpaca Paper.
.PARAMETER Once
  Start only: perform one recovery cycle then exit.
#>
[CmdletBinding()]
param(
  [switch]$DryRun,
  [string]$EnvFile = '',
  [switch]$Once
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
. (Join-Path $PSScriptRoot 'desk-command.ps1')
Invoke-DeskCommand -Name 'Start-Desk' -Command 'start' -NeedsKeys -ExtraArgs { if ($Once) { '--once' } } -EnvFile $EnvFile -DryRun:$DryRun
