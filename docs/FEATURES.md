# Features

## Onboarding

- [Created] Living maps and Docket phase/owner-decision tracking.
- [Created] Python 3.12 src package and import smoke; Ruff, strict mypy and pytest configuration.
- [Created] Verbatim owner-run PowerShell templates; existing structure/Docket gates preserved.
- [Created] Locked dev dependencies (`uv.lock`); fast gate (Ruff, mypy, pytest) passes.

## Planned capabilities

- Phase 0 acceptance pending: real paper identity/connectivity, brackets and recovery drills.
- Phase 1: watcher ingestion, deterministic eligibility, durable gates, recording and replay.
- Phase 2: Haiku triage, recall evaluation, isolated SDK worker and audited gateway.
- Phase 3: bounded evidence gathering, one analyst, veto judge and shadow research chain.
- Phase 4: independent controls, complete cost accounting, frozen epochs and forward paper activation.
- Phase 5: local HTML/CSV reports, proposal-only nightly review, backup/restore and operational burn-in.

## Phase 0 delivered, awaiting owner connectivity acceptance

- Validated paper-only policy: $25k modelled equity, 120 candidate names, IEX, 5-bps fills,
  configurable 2%/4% bracket prices, conservative calendar and FOMC handling.
- Versioned contracts, SQLite WAL migrations, durable event queue, intents, reservations,
  cumulative-fill ledger, persisted kill/activity/deadline state and account binding.
- Whole-share sizing, all initial hard limits (incl. entry spread guard), client-ID recovery after ambiguous calls,
  broker order updates plus REST reconciliation, partial/full bracket supervision,
  cancel-before-reduce recovery, half-day/DST calendar exits and health/status.
- Foreground owner scripts, read checks and explicit real-news-backed diagnostic submission.
  Missing keys fail closed; **FAILED: prerequisite missing (Alpaca paper keys)** remains
  the external acceptance result. No account, credential or broker order was created by
  the implementer. The Docket Phase 0 item stays open.
- Offline fake-broker tests, strict type/lint/format gates, package build, owner harness
  tests and dependency-free documentation checks.

No strategy performance claims are delivered.
Live execution, local LLM implementation, dashboard and distributed deployment are excluded.
See [roadmap](ROADMAP.md) and [architecture](ARCHITECTURE.md).

_Living doc — refresh with /project-docs when it drifts._
