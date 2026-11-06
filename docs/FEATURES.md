# Features

## Onboarding

- [Created] Living maps and Docket phase/owner-decision tracking.
- [Created] Python 3.12 src package and import smoke; Ruff, strict mypy and pytest configuration.
- [Created] Verbatim owner-run PowerShell templates; existing structure/Docket gates preserved.
- [Created] Locked dev dependencies (`uv.lock`); fast gate (Ruff, mypy, pytest) passes.

## Planned capabilities

- Phase 1 (remaining): owner market-day recording, finalize and replay (acceptance).
- Phase 2: Haiku triage, recall evaluation, isolated SDK worker and audited gateway.
- Phase 3: bounded evidence gathering, one analyst, veto judge and shadow research chain.
- Phase 4: independent controls, complete cost accounting, frozen epochs and forward paper activation.
- Phase 5: local HTML/CSV reports, proposal-only nightly review, backup/restore and operational burn-in.

## Phase 1 delivered so far (offline-tested; no live capture yet)

- Checksummed migration runner that registers Phase 0 databases without rewriting rows.
- Append-only observation journal, first-receipt news revisions, independent consumer offsets,
  feed cursors/gaps and fsynced hash-addressed raw payloads.
- One shared 150/min REST budget across trading, news and market data, with a nonblocking
  15/min background lane and request/wait/deferral counters.
- News stream and paginated REST recovery with durable continuations, overlap, generation
  barrier and readiness; IEX quote/bar stream with 30-symbol selection; historical SIP bars
  only when strictly older than 15 minutes, labelled enrichment and never executable.
- Numeric fact parsing (earnings, guidance, analyst targets; ambiguity abstains), immutable
  per-symbol opportunities with deterministic session timing, and execution-boundary
  admission from stored evidence; 3 s quote and 10 s account-snapshot limits.
- Durable gates (story/trigger dedupe, cooldowns, priority, generation leases, recorded
  expiry) and provider-independent budgets (atomic caps, idempotent settlement, held
  uncertain dispatch, recorded overspend); no model dispatch in Phase 1.
- Watchers (levels, bar-based moves incl. SPY, positions/orders, schedules with missed-slot
  records), dated morning-plan and calendar-snapshot validation, outbox-to-gate handoff, and a
  supervised background step that never blocks protection; status separates broker and
  ingestion readiness.
- Durable recording (`record-day`): boundary snapshot, ordered redacted broker calls and
  cycle markers, restart-resumable capture, delayed SIP enrichment kept separate, verified
  export with manifest, and a latency/coverage report.
- Offline replay (`replay`, `Invoke-Replay.ps1`): credential-free, network-refused, scratch
  storage, recorded broker matched by operation/arguments/occurrence, virtual time, labelled
  overlays, goldens; a checked-in synthetic day replays in the fast gate. Owner wrapper
  `Record-Day.ps1` records and finalizes a market day.
- Not yet: automatic entries, triage or research; only `record-day` runs ingestion (`start`
  does not). Phase 1 acceptance still needs an owner-recorded genuine market day.

## Phase 0 delivered and accepted on paper (2026-11-05)

- Validated paper-only policy: $25k modelled equity, 120 candidate names, IEX, 5-bps fills,
  configurable 2%/4% bracket prices, conservative calendar and FOMC handling.
- Versioned contracts, SQLite WAL migrations, durable event queue, intents, reservations,
  cumulative-fill ledger, persisted kill/activity/deadline state and account binding.
- Whole-share sizing, all initial hard limits (incl. entry spread guard), client-ID recovery after ambiguous calls,
  broker order updates plus REST reconciliation, partial/full bracket supervision,
  cancel-before-reduce recovery, half-day/DST calendar exits and health/status.
- Foreground owner scripts, read checks and explicit real-news-backed diagnostic submission.
  Missing keys fail closed. The owner's credentialed paper check and post-refactor re-check
  passed on 2026-11-05; the Docket Phase 0 item is done.
- Offline fake-broker tests, strict type/lint/format gates, package build, owner harness
  tests and dependency-free documentation checks.

No strategy performance claims are delivered.
Live execution, local LLM implementation, dashboard and distributed deployment are excluded.
See [roadmap](ROADMAP.md) and [architecture](ARCHITECTURE.md).

_Living doc — refresh with /project-docs when it drifts._
