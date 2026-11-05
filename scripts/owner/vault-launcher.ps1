<#
.SYNOPSIS
  Dot-source helper: run a command with secrets resolved by the 1Password vault broker (no op CLI, no prompt).

.DESCRIPTION
  Replaces `op run --env-file`. An env-file holds NAME=op://Vault/Item/field lines (blank lines and #
  comments are ignored). Get-VaultExecLauncher turns it into `node vault-exec.mjs --env NAME=ref ... --`;
  vault-exec resolves the references through the broker (service account, never a Windows Hello prompt)
  and puts the values only in the child's environment. Only references are ever on the command line.
  The vault repo is $env:ONEPASSWORD_VAULT_MCP_DIR or ~\projects\mcp-servers\onepassword-vault-mcp.
  Functions: Get-VaultExecLauncher, Get-VaultExecFailureCode. Defines functions only.
#>

function Get-VaultExecPath {
  $dir = if ($env:ONEPASSWORD_VAULT_MCP_DIR) { $env:ONEPASSWORD_VAULT_MCP_DIR } else { Join-Path $HOME 'projects\mcp-servers\onepassword-vault-mcp' }
  return (Join-Path $dir 'vault-exec.mjs')
}

# Parses an env-file of NAME=op://... references. Throws a secret-free message for anything else.
function Read-VaultReferences([string]$EnvFile) {
  $refs = [ordered]@{}
  foreach ($raw in (Get-Content -LiteralPath $EnvFile)) {
    $line = $raw.Trim()
    if (-not $line -or $line.StartsWith('#')) { continue }
    $eq = $line.IndexOf('=')
    $name = if ($eq -gt 0) { $line.Substring(0, $eq).Trim() } else { '' }
    $ref = if ($eq -gt 0) { $line.Substring($eq + 1).Trim().Trim('"', "'") } else { '' }
    if ($name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$' -or $ref -notmatch '^op://[^/]+/[^/]+/.+') {
      throw "env-file line is not NAME=op://Vault/Item/field (names only are shown): $($name)"
    }
    $refs[$name] = $ref
  }
  if ($refs.Count -eq 0) { throw 'env-file holds no op:// references.' }
  return $refs
}

# Returns @{ Exe; Args } where Args ends with '--'; append the real command after it.
function Get-VaultExecLauncher([string]$EnvFile) {
  $node = Find-Tool 'node'
  if (-not $node) { throw 'Node.js was not found on PATH (needed for the vault broker launcher).' }
  $vaultExec = Get-VaultExecPath
  if (-not (Test-Path -LiteralPath $vaultExec -PathType Leaf)) {
    throw "vault-exec.mjs was not found at $vaultExec (set ONEPASSWORD_VAULT_MCP_DIR to the onepassword-vault-mcp checkout)."
  }
  $launch = @($vaultExec)
  $refs = Read-VaultReferences $EnvFile
  foreach ($name in $refs.Keys) { $launch += @('--env', "$name=$($refs[$name])") }
  return @{ Exe = $node; Args = ($launch + '--') }
}

# After a failed run: the vault-exec error code from the log (POLICY_DENIED, BROKER_UNAVAILABLE, ...), or $null.
function Get-VaultExecFailureCode {
  if (-not $script:LogFile -or -not (Test-Path -LiteralPath $script:LogFile)) { return $null }
  $hit = Select-String -LiteralPath $script:LogFile -Pattern 'vault-exec:\s+([A-Z_]+):' | Select-Object -Last 1
  if ($hit) { return $hit.Matches[0].Groups[1].Value }
  return $null
}
