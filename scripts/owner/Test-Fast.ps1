<#
.SYNOPSIS
  Run the offline Phase 0 gate in the foreground.
.PARAMETER DryRun
  Describe commands without executing them.
#>
[CmdletBinding()]
param([switch]$DryRun)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
Initialize-OwnerRun 'Test-Fast'
$uv = Find-Tool 'uv'
if (-not $uv) { Complete-OwnerRun 1 'uv was not found on PATH.' }
$commands = @(@('ruff','check'), @('ruff','format','--check'), @('mypy'), @('pytest'))
foreach ($command in $commands) {
  if ($DryRun) { Write-Log "DRY RUN: uv run $command" }
  else {
    $code = Invoke-Native $uv (@('run','--locked','--offline') + $command) $script:RepoRoot
    if ($code -ne 0) { Complete-OwnerRun 2 "Fast gate failed (exit $code)." }
  }
}
Complete-OwnerRun 0
