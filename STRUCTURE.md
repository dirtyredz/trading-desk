# Structure

## Overview

Python 3.12 onboarding skeleton. Only the package initializer, import smoke test,
tool configuration and copied owner-script templates exist. All trading components
below are planned; do not pre-create empty future modules.

## Architecture at a glance

Trading service owns broker access and state; research worker returns advice;
audited Anthropic gateway owns model credentials. See [architecture](docs/ARCHITECTURE.md)
and the [approved file map](docs/plans/2026-11-02-build-plan.md#2-placement).

## Layout

```text
src/trading_desk/
  __init__.py                  # present; no behavior
  app.py, cli.py               # planned assembly and dispatch
  config/, contracts/, storage/, broker/, execution/, accounting/, runtime/
  data/, strategy/, watchers/, gates/, replay/, research/, triage/
  experiments/, reporting/     # all responsibility directories are planned
config/                       # planned nonsecret settings and epoch manifests
prompts/                      # planned versioned role prompts
scripts/owner/                # copied PowerShell templates
tests/unit/                   # import smoke; future responsibility-based tests
tests/replay/, tests/fixtures/, tests/evals/, tests/integration/ # planned
docs/                         # living maps, historical sources, Docket items
```

Enforced homes (planned homes reserve placement, not delivered features):

- `src/trading_desk/config/` — validated settings and 1Password access.
- `src/trading_desk/contracts/` — versioned event, decision, execution, research and experiment schemas.
- `src/trading_desk/storage/` — SQLite lifecycle, event/execution stores and SQL migrations.
- `src/trading_desk/broker/` — Alpaca SDK translation boundary.
- `src/trading_desk/execution/` — limits, sizing, order state, protection, reconciliation and session exits.
- `src/trading_desk/accounting/` — fill ledger, equity and operating expenses.
- `src/trading_desk/runtime/` — supervision, health, logging and backup.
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
- `src/trading_desk/app.py` — planned dependency assembly only.
- `src/trading_desk/cli.py` — planned command dispatch only.
- `config/` — nonsecret paper, universe, calendar and frozen epoch inputs.
- `prompts/` — immutable role/version prompt assets.
- `scripts/owner/` — owner entry points; owner-run 1.0.0 copied verbatim from `~/.claude/templates/scripts/`.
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
The current smoke test exposes only package importability. No runtime API has callers.
Keep files below about 800 lines. Root files are configuration/documentation only.
Runtime `.tmp/`, `.venv/`, `state/`, `audit/` and private recorded fixtures are ignored.

## Where to find things / structural debt

[Roadmap](docs/ROADMAP.md) maps phases; [Docket](docs/BACKLOG.md) owns work.
The approved plan predates the Docket stub and places scripts directly in `scripts/`;
this onboarding uses the explicitly requested `scripts/owner/` home instead.
The planned package has more than ten responsibility children; revisit grouping before
implementing that breadth, without creating speculative folders now.

_Living doc — refresh with /project-docs when it drifts._
