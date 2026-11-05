<#
.SYNOPSIS
  Register an owner opt-in logon task for foreground paper supervision.
.DESCRIPTION
  Uses the current Windows user. The 1Password vault broker (vault-exec, service account) resolves the references
  without a prompt, so the task needs no interactive Windows Hello. Does not start the task.
.PARAMETER DryRun
  Describe registration without changing Task Scheduler.
.PARAMETER EnvFile
  Existing file containing 1Password references, not plaintext keys.
#>
[CmdletBinding()]
param([switch]$DryRun, [string]$EnvFile = '')
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'owner-run.ps1')
Initialize-OwnerRun 'Install-DeskTasks'
try {
  if (-not $EnvFile -or -not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
    Complete-OwnerRun 1 'An existing 1Password reference -EnvFile is required.'
  }
  $EnvFile = (Resolve-Path -LiteralPath $EnvFile).Path
  if ($EnvFile.Contains('"')) { Complete-OwnerRun 1 'Unsupported quote in env-file path.' }
  $entry = Join-Path $PSScriptRoot 'Start-Desk.ps1'
  if ($DryRun) {
    Write-Log "DRY RUN: register TradingDesk-Paper at logon, using $entry. No task starts now."
  } else {
    $exe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -EnvFile "{1}"' -f $entry, $EnvFile
    $action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $script:RepoRoot
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
      -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName 'TradingDesk-Paper' -Action $action -Trigger $trigger `
      -Settings $settings -Description 'Paper-only desk; owner-installed. No outage-resistant close guarantee.' | Out-Null
  }
  Complete-OwnerRun 0
} catch {
  Complete-OwnerRun 2 'Task registration failed; verify current-user Task Scheduler permissions.'
}
