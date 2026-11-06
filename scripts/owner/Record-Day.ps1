<#
.SYNOPSIS
  record-day for the paper-only trading desk: record a market day, or finalize a capture.
.DESCRIPTION
  Runs from any working directory using the unchanged owner-run 1.0.0 harness.
  Logs under .tmp/owner-runs and ends with OK/FAILED. No secrets enter arguments.
  Recording runs the normal supervised writer with ingestion and recording enabled; it makes
  no automatic entries and refuses a second writer. Output: state/recordings/<session>/<capture-id>/.
  -Finalize (after the close plus more than 15 minutes) adds SIP enrichment, exports, verifies
  hashes and writes latency.json.
  Exit 1 means missing prerequisite; exit 2 means the child failed.
.PARAMETER DryRun
  Validate local prerequisites and describe the command; no broker access.
.PARAMETER EnvFile
  File of NAME=op://... 1Password references, resolved by the vault broker (no prompt); expected item: Trading/Alpaca Paper.
.PARAMETER Session
  Exchange session date to record (YYYY-MM-DD).
.PARAMETER Plan
  Path of the dated owner morning plan (label "owner") for that session.
.PARAMETER Finalize
  Capture directory to finalize instead of recording.
.PARAMETER Once
  Recording only: one supervision cycle, then exit.
#>
[CmdletBinding()]
param(
  [switch]$DryRun,
  [string]$EnvFile = '',
  [string]$Session = '',
  [string]$Plan = '',
  [string]$Finalize = '',
  [switch]$Once
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
. (Join-Path $PSScriptRoot 'desk-command.ps1')
Invoke-DeskCommand -Name 'Record-Day' -Command 'record-day' -NeedsKeys -ExtraArgs {
  if ($Finalize) {
    if (-not (Test-Path -LiteralPath $Finalize -PathType Container)) {
      Complete-OwnerRun 1 'Capture directory to finalize does not exist.'
    }
    '--finalize'; (Resolve-Path -LiteralPath $Finalize).Path
  } else {
    if ($Session -notmatch '^\d{4}-\d{2}-\d{2}$' -or -not $Plan) {
      Complete-OwnerRun 1 'Recording requires -Session YYYY-MM-DD and -Plan <dated owner plan>, or -Finalize <capture directory>.'
    }
    if (-not (Test-Path -LiteralPath $Plan -PathType Leaf)) {
      Complete-OwnerRun 1 'Morning plan file does not exist.'
    }
    '--session'; $Session; '--plan'; (Resolve-Path -LiteralPath $Plan).Path
    if ($Once) { '--once' }
  }
} -EnvFile $EnvFile -DryRun:$DryRun
