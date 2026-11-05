# Structure

## Overview

Python 3.12 Phase 0 implementation. Config, contracts, WAL storage, broker adapters,
execution, fill accounting and runtime controls are delivered. Research, ingestion,
watchers and experiment components remain planned; no empty future modules exist.

## Architecture at a glance

Trading service owns broker access and state; research worker returns advice;
audited Anthropic gateway owns model credentials. See [architecture](docs/ARCHITECTURE.md)
and the [approved file map](docs/plans/2026-11-02-build-plan.md#2-placement).

## Layout

```text
src/trading_desk/
  __init__.py                  # no behavior
  app.py, cli.py               # assembly/lifecycle and owner command dispatch
  config/, contracts/, storage/, broker/, execution/, accounting/, runtime/
  data/, strategy/, watchers/, gates/, replay/, research/, triage/
  experiments/, reporting/     # data through reporting remain planned
config/                       # paper policy, 120 candidate symbols, op reference template
prompts/                      # planned versioned role prompts
scripts/owner/                # owner commands and unchanged copied logging harness
tests/unit/                   # offline executor, adapter, storage and runtime tests
tools/documentation/          # dependency-free local-link checker and Node tests
tests/replay/, tests/fixtures/, tests/evals/, tests/integration/ # planned
docs/                         # living maps, historical sources, Docket items
```

Enforced homes (Phase 1+ homes reserve placement, not delivered features):

- `src/trading_desk/config/` — validated settings and 1Password access.
- `src/trading_desk/contracts/` — versioned event, decision, execution, research and experiment schemas.
- `src/trading_desk/storage/` — SQLite lifecycle, event/execution stores and SQL migrations.
- `src/trading_desk/broker/` — Alpaca SDK translation boundary: `base.py` Broker/Diagnostics protocols, `alpaca.py` adapter, `translate.py` SDK order mapping, `updates.py` order-update stream, `throttle.py` request budget and 429 backoff, `errors.py` redacted error text, `discovery.py` account lookup.
- `src/trading_desk/execution/` — limits, sizing, order state, protection, reconciliation and session exits; `service.py` Executor (lock/refresh holder, entry, tick), `partial.py` partial-fill OCO protection, `exits.py` exit/protect intent builders, `loss.py` daily-loss halt and start-equity bookkeeping.
- `src/trading_desk/accounting/` — fill ledger, equity and operating expenses.
- `src/trading_desk/runtime/` — supervision and writer mutex, health, logging, backup, and the owner `paper_check`/`close_all` flows with their protection watch and flat-wait.
- `src/trading_desk/data/` — feeds, calendars, reconnect/backfill and freshness.
- `src/trading_desk/strategy/` — deterministic news facts, eligibility and daily-plan validation.
- `src/trading_desk/watchers/` — levels, market moves and schedules.
- `src/trading_desk/gates/` — deduplication, priority and budget reservations.
- `src/trading_desk/replay/` — recording, virtual clock and deterministic playback.
- `src/trading_desk/research/` — worker, gateway, read tools and bounded agent chain.
- `src/trading_desk/triage/` — provider interface, Haiku routing and drop audits.
- `src/trading_desk/experiments/` — epochs, common cohorts, controls and shadow execution.
- `src/trading_desk/reporting/` — performance, statistics and report rendering.
- `src/trading_desk/__init__.py` — behavior-free package initializer.
- `src/trading_desk/app.py` — dependency assembly and lifecycle only.
- `src/trading_desk/cli.py` — owner command dispatch only: parse, assemble, dispatch, exit codes.
- `config/` — nonsecret paper, universe, calendar and frozen epoch inputs.
- `prompts/` — immutable role/version prompt assets.
- `scripts/owner/` — owner entry points; owner-run 1.0.0 copied verbatim from `~/.claude/templates/scripts/`. Desk wrappers are one `Invoke-DeskCommand` call each (`desk-command.ps1`, tested by `desk-command.test.ps1`).
- `tools/documentation/` — dependency-free local-link checker and Node tests.
- `tests/unit/` — fast offline tests grouped by responsibility.
- `tests/replay/` — recorded-input regression tests.
- `tests/fixtures/` — synthetic scenarios and private, ignored recorded days.
- `tests/evals/` — labeled triage calibration and holdout evaluation.
- `tests/integration/` — opt-in broker/SDK compatibility checks, outside the fast gate.
- `docs/` — living documentation, historical plans/research and command-managed items.

## Components, flows and conventions

Adapters emit contracts into durable storage; watchers/gates request research;
research returns proposals; execution rechecks trusted state and writes broker intents.
Accounting consumes fills; experiments/reporting consume the audited record.
Policy belongs in its responsibility module, never app/CLI or PowerShell.
The CLI assembles the executor. Alpaca is accessed only through `broker/`; the read-only
order-update thread sends data to a bounded queue, and the writer alone persists it.
`runtime/supervisor.py` owns the account-scoped Windows mutex and foreground loop. `runtime/paper_check.py` holds the paper-check and close flows, the protection watch and the flat-wait.
`storage/migrations/001_core.sql` ships in the wheel. `tests/unit/fakes.py` models broker
acceptance, delayed cancellation and fills independently; network calls fail in tests.
Keep files below about 800 lines. Root files are configuration/documentation only.
Runtime `.tmp/`, `.venv/`, `state/`, `audit/` and private recorded fixtures are ignored.

## Where to find things / structural debt

[Roadmap](docs/ROADMAP.md) maps phases; [Docket](docs/BACKLOG.md) owns work.
The approved plan predates the Docket stub and places scripts directly in `scripts/`;
this onboarding uses the explicitly requested `scripts/owner/` home instead.
The planned package has more than ten responsibility children; revisit grouping before
implementing that breadth, without creating speculative folders now.

_Living doc — refresh with /project-docs when it drifts._
