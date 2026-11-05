<#
.SYNOPSIS
  Dot-source helper: run one paper-desk CLI command through the owner-run harness (defines functions only).

.DESCRIPTION
  Every desk wrapper (Start-Desk.ps1, Invoke-Close.ps1, ...) is one call to Invoke-DeskCommand, so the
  shared flow lives here once: find uv, redact the Alpaca keys, resolve -EnvFile through the vault
  broker launcher (vault-launcher.ps1; no op CLI, no prompt), require keys for commands that need them,
  build the `uv run ... trading_desk.runtime.cli <command>` child, describe it under -DryRun, and map failures
  to exit codes (1 = missing prerequisite or vault broker error, 2 = the child failed).
  The wrapper dot-sources owner-run.ps1 first; this file dot-sources vault-launcher.ps1 itself.
  Functions: Invoke-DeskCommand.
#>
. (Join-Path $PSScriptRoot 'vault-launcher.ps1')

# -Name: log name. -Command: trading_desk.runtime.cli subcommand. -NeedsKeys: refuse to run without Alpaca keys
# (or -EnvFile references). -ExtraArgs: scriptblock returning extra child arguments; it runs after the
# prerequisite checks and may call Complete-OwnerRun to refuse (e.g. an unattested submission).
function Invoke-DeskCommand {
  [CmdletBinding()]
  param(
    [Parameter(Mandatory)][string]$Name,
    [Parameter(Mandatory)][string]$Command,
    [switch]$NeedsKeys,
    [scriptblock]$ExtraArgs,
    [string]$EnvFile = '',
    [switch]$DryRun
  )
  Initialize-OwnerRun $Name
  try {
    $uv = Find-Tool 'uv'
    if (-not $uv) { Complete-OwnerRun 1 'uv was not found on PATH.' }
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
    } elseif ($NeedsKeys -and (-not $env:ALPACA_API_KEY -or -not $env:ALPACA_SECRET_KEY -or
         $env:ALPACA_API_KEY.StartsWith('op://') -or $env:ALPACA_SECRET_KEY.StartsWith('op://'))) {
      Complete-OwnerRun 1 'prerequisite missing (Alpaca paper keys); pass -EnvFile with Trading/Alpaca Paper references (resolved by the vault broker).'
    }
    $child = @('run','--locked','--offline','python','-m','trading_desk.runtime.cli',$Command,'--root',$script:RepoRoot)
    if ($ExtraArgs) { $child += @(& $ExtraArgs) }
    if ($DryRun) {
      Write-Log "DRY RUN: would execute paper-only $Command from $script:RepoRoot; no broker calls."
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
}
