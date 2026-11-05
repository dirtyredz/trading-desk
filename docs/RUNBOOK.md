# Paper desk runbook

Complete the [README owner setup](../README.md#owner-paper-check) first. The expected
1Password item is `Trading/Alpaca Paper`. All commands resolve the repository from their
script path, log under `.tmp/owner-runs`, and end with `OK` or `FAILED`. Pass `-DryRun`
to describe work without contacting the broker; credentialed commands still validate
that injected keys or an `-EnvFile` reference are available.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Initialize-Desk.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Test-Fast.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Test-PaperBroker.ps1 -EnvFile .env
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Start-Desk.ps1 -EnvFile .env
```

Initialize validates the installed locked environment/configuration; install dependencies
first with `uv sync --locked`. Owner wrappers use offline locked uv execution and never
install from the network. Start is foreground; it starts no automated entry strategy.
Restart reads persisted state and reconciles before permitting diagnostics. A global
Windows mutex prevents a second writer to the same paper account. `-Once` runs one
supervision cycle, then exits without claiming ongoing protection supervision.

From another terminal:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Get-DeskStatus.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Invoke-KillSwitch.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Stop-Desk.ps1
```

Kill durably requests cancellation of working entry parents; held protection remains.
The running writer consumes the request. If offline and keys are unavailable, the command
reports failure to contact the broker but the kill request survives for the next start.
Stop requests graceful shutdown and does not flatten. Wait for the foreground service to
exit before running these operations (they require the same account mutex):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Invoke-Close.ps1 -EnvFile .env
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Start-Desk.ps1 -EnvFile .env
```

Close latches kill, cancels/reconciles orders and requests market reductions, then polls
broker positions for up to 30 s (honoring 429 backoff) until flat. If fills or
cancellation remain pending at that bound it returns FAILED; Start continues supervision. A healthy
HTTP acknowledgment is not flatness. Inspect broker positions and status; any close breach
remains recorded. After confirmed recovery, stop the service and explicitly reset:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Reset-KillSwitch.ps1 -EnvFile .env
```

Reset fails if reconciliation/protection is unresolved or the same-day loss halt applies.
Never clear state to bypass an unknown submission. Retain the client ID and inspect the
paper broker account. A timeout or 404 is not sufficient evidence to send another order.

Optional owner-only logon task registration (not needed for acceptance):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Install-DeskTasks.ps1 -EnvFile .env -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Install-DeskTasks.ps1 -EnvFile .env
```

This registers `TradingDesk-Paper` for the current user, with bounded restart attempts;
it does not start the task. The vault broker (service account) resolves the references
without a prompt for that user; if it is not provisioned the task fails with a `vault-exec` error code. Do not promise outage-resistant close on a PC.

## Required owner acceptance

Verify the paper UUID, $25k starting balance, IEX quote and news read entitlement. Check
news stream inclusion and symbol-count limits separately; REST is not proof. Use the
README explicit real-news diagnostic command and confirm entry, stop and target in Alpaca.
Exercise restart after submission, partial fill cancellation, kill persistence and a real
scheduled close. Confirm fills and 5-bps costs in the local ledger. The fake-broker suite
proves state-machine behavior, not broker execution semantics or latency guarantees.

## Finding the paper account ID

The Alpaca dashboard shows only the account number. With `expected_account_id` empty,
`Test-PaperBroker.ps1` performs a read-only `GET /v2/account` on the paper endpoint, prints
the account number and UUID, then fails with the line to set in `config/paper.toml`.
Start, close and every order path still refuse an empty or mismatched ID.
