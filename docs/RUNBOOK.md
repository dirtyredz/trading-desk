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

## Phase 1 market-day recording

Phase 1 acceptance needs one genuine market-day recording, finalized and replayed. It has
not happened yet. Record-Day is the normal supervised writer with ingestion and recording
on: it makes no automatic entries, existing positions keep normal protection and
reconciliation, and it takes the same account mutex as Start-Desk (stop Start-Desk first;
a second writer is refused). Output goes to the ignored
`state/recordings/<session>/<capture-id>/`. Stop it with `Stop-Desk.ps1` like the normal desk.

1. Install with `uv sync --locked`, then run the fast gate (CLAUDE.md "Fast gate", plus `uv build`).
2. Run `Test-PaperBroker.ps1 -EnvFile <absolute-env-path>` without `-Submit`. Verify paper
   identity, clock/calendar and available entitlements.
3. Prepare a dated owner plan and calendar snapshot. Copy `config/morning-plan.example.json`
   (illustrative only), set `"label": "owner"`, the session date, `created_at`/`expires_at`,
   watchlist, levels and moves. Symbols must be in the universe (plus SPY); any risk-setting
   field (qty, size, stop, target) is rejected. `config/calendars.json` is a labelled example
   and drives nothing. An owner snapshot (`label` "owner", `source`, `retrieved_at`,
   `coverage`, `symbols`, `earnings`, `fomc`) from a free earnings API enables earnings and
   FOMC schedule slots; names outside coverage stay unknown.
4. Before the open:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Record-Day.ps1 -EnvFile C:\abs\.env -Session 2026-11-09 -Plan C:\abs\plan.json
```

   `-DryRun` performs no broker access; `-Once` runs a single cycle.
5. Observe through the close. Controlled reconnect or restart drills are explicit owner
   actions; keep their gap evidence.
6. After the close plus more than 15 minutes, finalize:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Record-Day.ps1 -Finalize state\recordings\2026-11-09\<capture-id> -EnvFile C:\abs\.env
```

   Finalize fetches historical SIP bars (labelled enrichment, never executable, exported to
   `sip-enrichment.jsonl`), exports `events.jsonl`, `broker.jsonl` and `payloads/`, writes
   `manifest.json` last, verifies every hash and marks the capture complete or incomplete.
   It also writes `latency.json`: publication-to-first-receipt, revision-to-receipt and
   receipt-to-durable-write (p95 < 1 s target reported met or not met), gaps, quote age and
   spread by feed, subscription omissions and REST waiting; non-estimable measures say so.
   Run too early, it reports SIP "not yet available"; run it again later. Missing SIP
   entitlement is reported in coverage, never substituted.
7. Replay without credentials (no `-EnvFile`; outbound network is refused):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Invoke-Replay.ps1 -Fixture state\recordings\2026-11-09\<capture-id>
```

   Replay uses isolated scratch storage (default under ignored `state/replays/`), never the
   live `state/desk.sqlite3`, and writes `replay-output.json`. If the fixture has
   `expected.json` it compares and fails on any difference. `-Output <dir>` and `-DryRun`
   are available. To keep a private golden, copy a reviewed `replay-output.json` to the
   capture's `expected.json`; later replays then fail on any drift. The checked-in synthetic day (`tests/fixtures/scenarios/synthetic-day/`)
   is replayed by the unit tests.

Interruption: if Record-Day crashes or is stopped and restarted on the same session, the
same capture resumes and a restart marker is recorded. An interrupted capture stays marked
capturing/incomplete until finalized.

Private artifacts: genuine recordings, their golden outputs and latency reports stay
private (`state/` is git-ignored); keep them, do not commit them.

`Get-DeskStatus.ps1` reports executor `ready` (broker reconciliation) separately from
`ingestion_ready`, plus feed status, open gaps, pending and oldest pending jobs, queue
depth, subscription omissions and budget pressure.

Entitlement checks: news stream inclusion and the 30-symbol limit remain unverified until
this recording; a REST read does not establish either.
