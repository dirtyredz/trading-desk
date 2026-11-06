<#
.SYNOPSIS
  replay for the paper-only trading desk: replay a capture or fixture offline.
.DESCRIPTION
  Runs from any working directory using the unchanged owner-run 1.0.0 harness.
  Logs under .tmp/owner-runs and ends with OK/FAILED. Needs no credentials: replay branches
  before any credential loading, refuses outbound network, and writes only to isolated scratch
  storage (default state/replays/<capture>-<time>/), never the live desk database. Writes
  replay-output.json and fails when the fixture's expected.json differs.
  Exit 1 means missing prerequisite; exit 2 means the child failed.
.PARAMETER DryRun
  Validate local prerequisites and describe the command; no replay is run.
.PARAMETER Fixture
  Capture or fixture directory (with manifest.json).
.PARAMETER Output
  New or empty directory for the scratch database and replay-output.json.
#>
[CmdletBinding()]
param(
  [switch]$DryRun,
  [string]$Fixture = '',
  [string]$Output = ''
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
. (Join-Path $PSScriptRoot 'desk-command.ps1')
Invoke-DeskCommand -Name 'Invoke-Replay' -Command 'replay' -ExtraArgs {
  if (-not $Fixture -or -not (Test-Path -LiteralPath (Join-Path $Fixture 'manifest.json') -PathType Leaf)) {
    Complete-OwnerRun 1 'Replay requires -Fixture <directory containing manifest.json>.'
  }
  '--fixture'; (Resolve-Path -LiteralPath $Fixture).Path
  if ($Output) { '--output'; [IO.Path]::GetFullPath($Output) }
} -DryRun:$DryRun
