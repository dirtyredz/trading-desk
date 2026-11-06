# Structure

## Overview

Python 3.12. Phase 0 (config, contracts, WAL storage, broker adapters, execution, fill
accounting, runtime controls) is delivered and live-proven on paper. Phase 1 so far adds
migrations, the durable input journal, the shared REST budget, news/market feed adapters,
news recovery (not yet wired into `start`), numeric facts, opportunity eligibility and
execution-boundary admission, durable gates and budgets, watchers and the supervised
signal step, durable recording (`record-day`) and offline replay (`replay`). Triage,
research, experiments and reporting remain planned; no empty future modules exist.

## Architecture at a glance

Trading service owns broker access and state; research worker returns advice;
audited Anthropic gateway owns model credentials. See [architecture](docs/ARCHITECTURE.md)
and the [approved file map](docs/plans/2026-11-02-build-plan.md#2-placement).

## Layout

```text
src/trading_desk/
  __init__.py                  # no behavior
  config/, contracts/, storage/, broker/, execution/, accounting/, runtime/
  signals/                     # Phase 1 signal pipeline: data/, strategy/, gates/, watchers/
  evaluation/                  # replay/ (recording, fixtures, offline replay); later experiments, reporting
config/                       # paper, ingestion, strategy and gate policy, example plan/calendar, 120 candidate symbols, op reference template
scripts/owner/                # owner commands and unchanged copied logging harness
tests/unit/                   # offline executor, adapter, storage, runtime and replay tests
tests/fixtures/scenarios/     # checked-in synthetic replay day
tools/documentation/          # dependency-free local-link checker and Node tests
docs/                         # living maps, historical sources, Docket items
```

Enforced homes (each exists on disk):

- `src/trading_desk/__init__.py` — behavior-free package initializer.
- `src/trading_desk/config/` — validated execution settings (`settings.py`), Phase 1 ingestion policy (`ingestion.py`), strategy timing/authority policy (`strategy.py`), gate and budget policy (`gates.py`) and 1Password access.
- `src/trading_desk/contracts/` — immutable, versioned domain records: `events.py` (`Record`, `RunRecord`, legacy `Event`), `decisions.py`, `execution.py`, `content.py` (`canonical_json`, `content_hash`, `Sha256`, `IntegrityError`: the one content-identity implementation), `feeds.py` (feed names, `BudgetDeferred`, `TokenExpired`, `StreamSignal`, `NewsPage` and the news/market provider protocols), `ingestion.py` (`EventEnvelope`, journal `Observation`/`Appended`, `FeedState`, `FeedGap`), `market_data.py` (`MarketObservation`, `executable_quote`), `opportunities.py` (`NumericFact`, `NewsFacts`, `Opportunity`, dispositions), `gates.py` (`JobRequest`, `Job`, `Transition`, `Reservation`, budget `Usage` and `AdmissionCheck`), `watchers.py` (`Trigger`, `DailyPlan`, `CalendarSnapshot`, `ScheduleSlot`), `recording.py` (`CaptureSession`, `BrokerCall`, `Manifest`).
- `src/trading_desk/storage/` — all SQLite persistence, SQL migrations and raw-payload storage: `database.py` WAL lifecycle (`transaction`, nestable `atomic`, `columns`), `migrate.py` ordered checksummed migrations and legacy registration, `migrations/NNN_*.sql`, `status_reader.py` read-only status snapshot, `recording_store.py` capture sessions, broker calls, artifact inventory and the logical-state dump/restore (`LOGICAL_TABLES` registry); it reads no other store's tables directly.
- `src/trading_desk/storage/execution/` — `execution_store.py` intents/orders/metadata/activity, `fill_store.py` append-only fill ledger (shares the caller's transaction), `event_store.py` legacy diagnostic events.
- `src/trading_desk/storage/ingestion/` — `ingestion_store.py` observation journal/news revisions/consumer offsets plus journal export rows and replay restore, `feed_store.py` feed recovery state and gaps plus gap export rows and replay restore, `blob_store.py` hash-addressed raw payloads.
- `src/trading_desk/storage/signals/` — `opportunity_store.py` immutable facts/opportunities and dispositions, `gate_store.py` dedupe/jobs/leases/cooldowns/transitions, `budget_store.py` reservations, attempts, settlements and overspend under immediate transactions, `watcher_store.py` watcher state, trigger outbox, schedule slots and input snapshots.
- `src/trading_desk/broker/` — Alpaca SDK and transport boundary: `base.py` Broker/Diagnostics protocols, `alpaca.py` trading adapter, `translate.py` SDK order mapping, `updates.py` order-update stream, `transport.py` bounded SDK HTTP session, `throttle.py` shared request budget, background lane (raises `contracts/feeds.BudgetDeferred`) and 429 backoff, `errors.py` redacted error text, `discovery.py` account lookup.
- `src/trading_desk/broker/feeds/` — ingestion adapters implementing the `contracts/feeds.py` protocols: `news.py` envelopes and one-page news reads, `news_stream.py`, `market_data.py` IEX snapshots and historical SIP pages, `market_stream.py` IEX quotes/bars, `stream_thread.py` stream thread and SDK reconnect hooks.
- `src/trading_desk/execution/` — sole order authority: limits, sizing, order state, protection, reconciliation and session exits; `service.py` Executor (lock/refresh holder, entry, tick), `admission.py` entry evidence recomputed from stored opportunities or diagnostic events, `partial.py` partial-fill OCO protection, `intents.py` entry/exit/protect intent builders, `loss.py` daily-loss halt and start-equity bookkeeping.
- `src/trading_desk/accounting/` — fill arithmetic and cost rules (delta, monotonicity, correction); no SQL.
- `src/trading_desk/runtime/` — assembly, command dispatch, ownership and supervision: `assembly.py` dependency assembly/lifecycle (`open_desk`/`Desk`, one shared REST budget), `ingestion.py` read workers coordinated with the single writer, `pipeline.py` the noncritical signal step after protection (strategy, watchers, outbox-to-gates handoff, health publication), `cli.py` owner command dispatch (parse, assemble, dispatch, exit codes; the `trading-desk` entry point), `record_day.py` owner record-day and finalize flows, `writer_lock.py` account writer mutex, `supervisor.py` foreground loop (injectable clock, optional background step), `health.py` (via `storage/status_reader.py`), `logging.py`, and `paper_check.py` owner paper-check/close flows with their protection watch and flat-wait.
- `src/trading_desk/signals/` — signal pipeline grouping parent: behavior-free `__init__.py` and `stores.py`, the narrow store protocols its consumers depend on (signals imports `contracts/` and `config/` only; `runtime/` wires the concrete stores).
- `src/trading_desk/signals/data/` — `news.py` catch-up state machine, `subscriptions.py` 30-symbol stream selection, `freshness.py` ingestion readiness, `calendars.py` provider-neutral earnings/FOMC snapshot import (unknown stays unknown).
- `src/trading_desk/signals/strategy/` — `news_facts.py` conservative numeric templates, `eligibility.py` pure authority/timing, `opportunities.py` journal consumer writing facts and opportunities, `daily_plan.py` morning-plan validation (no risk fields, dated, universe-only).
- `src/trading_desk/signals/gates/` — `deduplication.py` dedupe/cooldown keys and job requests, `priority.py` deterministic rank and order, `budget.py` cap rules and the reserve/dispatch/settle/release workflow.
- `src/trading_desk/signals/watchers/` — pure producers `levels.py`, `market_moves.py`, `positions.py`, `schedule.py`, and `runner.py` committing watcher state, checkpoints and outbox triggers together.
- `src/trading_desk/evaluation/` — evaluation grouping parent; behavior-free `__init__.py` only.
- `src/trading_desk/evaluation/replay/` — `recording_broker.py` ordered, redacted broker-call capture, `artifacts.py` the capture/fixture artifact format (names, atomic writes, byte/code/config hashes, manifest, verification), `recorder.py` capture start/resume, cycle markers, export and finalize, `enrichment.py` delayed SIP enrichment, `latency.py` latency/coverage summary, `fixture.py` fixture loading/verification and labelled overlays, `clock.py` virtual cycle clock, `recorded_broker.py` playback matched by operation/arguments/occurrence, `runner.py` offline replay in scratch storage with network refused.
- `config/` — nonsecret inputs: `paper.toml` (+ `paper.env.example`), `ingestion.toml`, `strategy.toml`, `gates.toml`, `universe.toml`, `calendars.json` and `morning-plan.example.json`.
- `scripts/owner/` — owner entry points; owner-run 1.0.0 copied verbatim from `~/.claude/templates/scripts/`. Desk wrappers (including `Record-Day.ps1` and `Invoke-Replay.ps1`) are one `Invoke-DeskCommand` call each (`desk-command.ps1`, tested by `desk-command.test.ps1`).
- `tools/documentation/` — dependency-free local-link checker and Node tests.
- `tests/unit/` — fast offline tests grouped by responsibility, including fast replay tests; `synthetic_day.py` records the synthetic replay day.
- `tests/fixtures/` — checked-in synthetic scenarios (`scenarios/synthetic-day/`, byte-exact via `.gitattributes`); genuine recordings stay in ignored `state/recordings/`.
- `docs/` — living documentation, historical plans/research and command-managed items.

### Planned (not yet on disk)

Reserved placement from the [Phase 1 plan](docs/plans/2026-11-05-phase1-plan.md#2-placement);
move a line into the enforced list when its directory lands. No empty packages.

- `src/trading_desk/signals/triage/`, `src/trading_desk/signals/research/` — later phases.
- `src/trading_desk/evaluation/experiments/`, `src/trading_desk/evaluation/reporting/` — later phases.
- `prompts/` — immutable role/version prompt assets.
- `tests/evals/` — labeled triage calibration and holdout evaluation.
- `tests/integration/` — opt-in broker/SDK compatibility checks, outside the fast gate.

## Components, flows and conventions

Adapters emit contracts into durable storage; watchers/gates request research;
research returns proposals; execution rechecks trusted state and writes broker intents.
Accounting consumes fills; experiments/reporting consume the audited record.
Policy belongs in its responsibility module, never app/CLI or PowerShell.
`signals/` depends on `contracts/` and `config/` only (guarded by `tests/unit/test_dependency_direction.py`); `runtime/` wires concrete stores into its `signals/stores.py` protocols.
`runtime/cli.py` assembles the executor through `runtime/assembly.py`. Alpaca is accessed only through `broker/`; the read-only
order-update thread sends data to a bounded queue, and the writer alone persists it.
`runtime/writer_lock.py` owns the account-scoped Windows mutex; `runtime/supervisor.py` the foreground loop. `runtime/paper_check.py` holds the paper-check and close flows, the protection watch and the flat-wait.
`storage/migrations/*.sql` ship in the wheel; `storage/migrate.py` applies them on open. `tests/unit/fakes.py` models broker
acceptance, delayed cancellation and fills independently; network calls fail in tests.
Keep files below about 800 lines. Root files are configuration/documentation only.
Runtime `.tmp/`, `.venv/`, `state/`, `audit/` and private recorded fixtures are ignored.

## Where to find things / structural debt

[Roadmap](docs/ROADMAP.md) maps phases; [Docket](docs/BACKLOG.md) owns work.
The approved plan predates the Docket stub and places scripts directly in `scripts/`;
this onboarding uses the explicitly requested `scripts/owner/` home instead.
Phase 1 homes nest under two grouping parents (`signals/`, `evaluation/`) so the package
root stays at ten children; see the 2026-11-05 grouping ADR.

_Living doc — refresh with /project-docs when it drifts._
