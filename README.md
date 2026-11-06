# trading-desk

Python 3.12 paper-only deterministic executor on devpc. Phase 0 implements durable
intents, risk limits, fill costs, restart reconciliation, bracket supervision and owner
controls. No LLM, Anthropic dependency, watcher or triage exists. Live mode is rejected.
Paper connectivity and execution acceptance remain pending owner credentials.

Start with [STRUCTURE.md](STRUCTURE.md), [architecture](docs/ARCHITECTURE.md),
[decisions](docs/DECISIONS.md), [gotchas](docs/GOTCHAS.md) and [roadmap](docs/ROADMAP.md).
The [approved plan](docs/plans/2026-11-02-build-plan.md) defines future implementation.

## Development

Use Python 3.12 and uv. Install the locked dev tools with `uv sync --locked`.

From the repository root, the fast gate is:

```powershell
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/owner-run.test.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/desk-command.test.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/vault-launcher.test.ps1
dk check
```

Set `UV_OFFLINE=1` and `UV_PYTHON_DOWNLOADS=never` for no-download verification.
Pytest defaults to offline unit tests, including a synthetic restart/recovery sequence.
`uv build` produces the installable package, including SQL migrations. Recorded-day
recording and replay commands are in the runbook. Run `node --test tools/documentation/check.test.mjs` and
`node tools/documentation/check.mjs` for the documentation tooling.
The global style Stop hook does not run Ruff yet; use these commands explicitly.

Secrets come from 1Password runtime injection, never committed config, prompts
or logs. No credentials are needed for unit tests. Owner steps use the copied
`scripts/owner/` harness, resolve their own paths and log under ignored `.tmp/`.
Track work through [Docket](docs/BACKLOG.md); preserve the existing pre-push gate.

## Owner paper check

1. Create an Alpaca **paper** account and set its starting balance to **$25,000**.
   The dashboard shows only the account number, so leave `expected_account_id`
   empty at first: the step-3 check reads the paper account, prints its UUID and
   number, then fails with the exact line to put in `config/paper.toml`. Set it and re-run.
   Review the 120 candidate symbols, price caps and FOMC dates before operation.
2. In 1Password, create item **Alpaca Paper** in vault **Trading**, with fields
   **api-key** and **secret-key** containing the paper keys. The agent does not
   access 1Password directly or create the account. The `-EnvFile` references are resolved
   by the 1Password vault broker (`vault-exec.mjs` in onepassword-vault-mcp, service account, no prompt, no `op`);
   the Trading vault must be in the service account's scope (otherwise the run fails with `POLICY_DENIED`).
3. Copy `config/paper.env.example` to ignored `.env`; it contains only `op://`
   references. Adjust the vault reference if necessary. Run from this worktree:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Test-PaperBroker.ps1 -DryRun -EnvFile .env
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Test-PaperBroker.ps1 -EnvFile .env
```

Without injected keys or a reference env-file, the check fails closed, including
`-DryRun`. With references, DryRun validates local prerequisites without reading
1Password or calling Alpaca. The real check verifies account identity, clock/calendar,
IEX quote and news REST reads. News streaming entitlement and symbol caps still require
owner verification; a successful REST read does not establish stream entitlement.

For the small execution check, review a real primary Benzinga article with qualifying
hard numbers, wait at least 15 minutes after publication, and run during the regular
entry window (replace the example ID and symbol):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Test-PaperBroker.ps1 -EnvFile .env -Submit -Symbol AAPL -NewsId REAL_NEWS_ID -Category earnings -ConfirmNumeric
```

This uses the normal executor caps and supervises only until the entry is settled: it exits 0
once the fill is protected (bracket legs, or the replacement OCO after a partial fill), printing
symbol, filled quantity, average price, stop and take-profit and leaving the broker-side
protection in place; it also exits 0 flat if the entry expires unfilled. A protection failure,
kill, or no result within 5 minutes prints FAILED with a nonzero exit.
The article is fetched from Alpaca, not supplied as trusted local text. Numeric/category
attestation stays an explicit owner diagnostic step; Phase 1 numeric parsing creates
opportunities on its own path and never relabels a diagnostic event. All Phase 0
records carry `run_id=diagnostic` and are excluded from the later experiment.
See the [runbook](docs/RUNBOOK.md) for status, kill/reset, flatten and restart procedures.

## Phase 1 recording and replay

Phase 1 slices 1-8 are code-complete offline; acceptance still needs an owner-run genuine
market-day recording. Procedure: [runbook](docs/RUNBOOK.md#phase-1-market-day-recording).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Record-Day.ps1 -EnvFile <abs-env> -Session YYYY-MM-DD -Plan <abs-plan>
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Record-Day.ps1 -Finalize <capture-dir> -EnvFile <abs-env>
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Invoke-Replay.ps1 -Fixture <capture-dir>
```

Replay needs no credentials and never touches the live database.
