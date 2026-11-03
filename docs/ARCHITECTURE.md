# Architecture

Design map, not implemented behavior. Authority: [approved plan](plans/2026-11-02-build-plan.md),
informed by the [architecture review](research/2026-11-02-architecture-soundness.md).

## Process and credential boundaries

| Role | Owns | Must not have |
|---|---|---|
| Trading service | Alpaca credentials, ingestion, SQLite writes, deterministic gates and orders | Model-derived execution authority |
| Research worker | Bounded Agent SDK tasks and explicit read tools | Broker credentials, 1Password token, shell, state writes or order tools |
| Anthropic gateway | Dedicated API key, budget enforcement, actual request/response audit | Brokerage credentials |

SQLite WAL lives on local disk; a named mutex and transactions enforce one trading
writer. No message broker, distributed database or dashboard is needed. Secrets enter only
through 1Password runtime injection. SDK ambient settings/tools and subscription
fallback must be disabled. The gateway persists request bodies before forwarding
through `ANTHROPIC_BASE_URL`; authentication headers never enter audit blobs.

## Data flow

1. Alpaca adapters persist news, quotes and account updates before acknowledgment.
   Watchers observe symbol levels, large moves, SPY, held positions and schedules.
2. Deterministic facts/eligibility create a common opportunity before triage and
   fan it out to independent control books. Only authenticated primary Benzinga
   news can authorize entry, in quantified earnings, guidance or analyst actions.
3. Durable gates deduplicate, prioritize, reserve budgets and apply cooldowns.
   Entries wait at least 15 minutes after publication; stale/expired inputs abstain.
4. Haiku triage scores relevance; held/watchlist names and configured triggers
   bypass it. Audit 5% of drops; malformed/time-out results remain unresolved.
5. Haiku gatherer produces evidence; one Sonnet analyst proposes enter/abstain/exit.
   A Haiku judge returns only veto/no_veto for the exact proposal hash.
6. Executor repeats eligibility, sizing, exposure and risk checks against current
   trusted state, reserves capacity and persists an intent before broker submission.
   A verdict cannot override a failed check. Missing verdict/audit blocks entry.
7. Broker updates and REST reconciliation drive idempotent fills, protection and
   accounting. Reconnect backfills news; restart reconciles orders before entries.
   Ambiguous submission reuses the client-order ID, never a replacement intent.

Kill state survives restart and preserves protective exits. Partial fills start a
five-second protection deadline; cancel/reconcile before replacement protection or
flattening. Intraday entry cutoff is close minus 45 minutes, flatten starts minus
15, confirmed flat target minus five, using the actual exchange calendar.

## Schema map

All records carry schema version, run/mode and correlation IDs. Use aware UTC times,
decimal strings for money, whole shares, and New York exchange-session dates.
The plan's schema table is authoritative for full fields.

| Contract | Essential content / invariant |
|---|---|
| EventEnvelope | Sequence, provider/revision, publication/update/receipt times, symbols/feed, raw hash; adapter assigns authority |
| NewsFacts | Comparable numbers, units/period, source offsets, parser version; ambiguity abstains |
| Opportunity | Primary event/cohort, story key, facts, universe/watchlist versions, eligibility/expiry |
| TriageResult / DailyPlan | Versioned score, bypass/audit routing; bounded watchlist/levels cannot change limits |
| ResearchTask / EvidenceBundle | Event/cohort, cutoff/deadline, budget, source snapshots, retrieval times and uncertainty |
| DecisionProposal | Action, symbol, evidence, epoch, holding policy, expiry and transcript hashes; no executable quantity |
| RiskAssessment / JudgeVerdict | Named checks, exposure snapshot, veto reasons and exact proposal hash |
| OrderIntent | Stable intent/client IDs, trusted versions, calculated quantity/brackets, reservations and submission state |
| TradeLog / PositionState | Append-only fills/transitions/costs; reconciled holdings, protection, deadlines and P&L |
| GateState | Dedupe, leases, counters, reservations, actual spend and persistent kill state |
| LLMCall | Actual model/SDK versions, raw requests/responses/tool fragments, usage, retries, costs and failures |
| EpochManifest | Frozen code/lock/prompts/models/tools/feed/strategy/risk/control/cost/statistical versions |
| ControlOutcome / DailyEquity | Cohort disposition, shadow fills, cash/holdings/marks/dividends, full costs and coverage |

Audit blobs are append-only and hash-addressed. Replay uses recorded model outputs
and observation cutoffs with no network; it verifies plumbing, not renewed LLM choices.
Rules-only, matched-event SPY, SPY buy-and-hold and Claude shadow books retain all
opportunities, including drops/vetoes. Charge 15 bps per fill, with 10/20-bps sensitivity,
and all model/data overhead. Nightly review proposes a new epoch without editing the active one.

_Living doc — refresh with /project-docs when it drifts._
