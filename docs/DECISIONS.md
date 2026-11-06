# Decisions

Accepted design, pending implementation. Sources: [plan](plans/2026-11-02-build-plan.md)
and [review §7](research/2026-11-02-architecture-soundness.md#7-top-changes-ranked-by-impact).

## 2026-11-06 - An exit in flight is exempt from protection recovery

Owner decision. Phase 0 latched a kill whenever protection was removed for a reduction, so every
scheduled session close needed an owner reset (Docket dk-5b06d0c3, seen in the synthetic day).
Chosen: `execution/protection.py::exit_in_flight` - a working (non-terminal) closing-side exit order
for the symbol whose remaining open quantity (`qty - filled_qty`) covers the full held quantity
means missing protection is not a protection-recovery kill. It is re-evaluated every refresh, so a
partial fill that leaves the open remainder short of the position latches again. Unchanged latch: exit
rejected/cancelled/expired, covering less than held, no exit, wrong side. Bounded: the exemption
lapses `EXIT_GRACE` (10 minutes, the existing flat-confirmation window behind `close_breach`) after
the exit intent's creation; an exit still working with the position held past it latches. `reduce()`
suppresses the check for its own symbol only during its post-cancel refresh (the exit cannot exist
until cancels settle); a failed exit submission therefore still latches on the next refresh.
Rejected: keeping the latch (owner reset every day); an unbounded exemption (hides a stuck exit).

## 2026-11-06 - signals depends on contracts only; one content-hash implementation

Chosen: `signals/` imports `contracts/` and `config/` only. Consumers declare what they need as
narrow protocols in `signals/stores.py`; `runtime/` (and replay) wires the concrete `storage/`
stores, which satisfy them structurally. The feed seams that were in `broker/feeds/ingestion.py`
(feed names, `BudgetDeferred`, `TokenExpired`, stream signals, pages, provider protocols) and
the journal/budget value types (`Observation`, `Appended`, `Usage`) moved into `contracts/`, so
importing a signal module never loads the Alpaca SDK or SQLite stores. A guard test enforces
it. Canonical JSON and content hashing have one implementation (`contracts/content.py`); its
`spaced` form preserves the news hashes already stored. Recording splits into the artifact
format (`artifacts.py`), SIP enrichment (`enrichment.py`) and capture lifecycle/export
(`recorder.py`); journal and gap export/restore belong to `IngestionStore` and `FeedStore`, so
`RecordingStore` writes only capture tables plus the logical-state dump/restore. Rejected:
protocols beside each concrete store (signals would still import storage), one protocol per
consumer file (three copies of the unit-of-work seam), and normalising news hashes to the
compact form (would break dedupe against stored revisions).

## 2026-11-06 - Replay drives the real supervisor in virtual time

Chosen: replay reuses `supervisor.run`, the executor and `build_pipeline` with a recorded
broker and a virtual clock built from recorded cycle markers, one process lifetime per segment;
inputs are injected per cycle by durable-write time. The replay of a capture reproduces the live
run's compared tables exactly (tested against the recorded synthetic day, restart included).
Overlays are separate labelled files whose sequences follow the injection order. Rejected:
a separate replay engine (would test itself, not the desk), matching broker calls by global
order only (brittle across harmless reordering; per-call occurrence is what must match), and
falling back to live data on a mismatch.

## 2026-11-06 - Record at the writer boundary; SIP is separate enrichment

Chosen: a capture starts with a one-transaction logical-state dump plus the journal position,
then records every broker call, order-update drain, supervision cycle, kill request and restart
in order, so replay can drive the same supervisor with recorded responses. Inputs stay in the
observation journal and are exported, not duplicated. SIP bars are fetched only after the
close plus more than 15 minutes, stored as `enrichment` with their real retrieval time, and
exported to their own file; they never enter `events.jsonl` or an executable quote. Exports
are file-by-file atomic with the manifest last; only a finalized, re-verified export is
`complete`. Rejected: snapshotting the SQLite file (not a logical boundary, carries volatile
rows), recording raw HTTP (credentials and headers), and mixing SIP into the live timeline
(look-ahead).

## 2026-11-06 - Watchers write an outbox; storage splits by responsibility

Watchers are pure producers driven by one runner that commits state, the journal checkpoint
and outbox triggers together; the gate handoff offers and acknowledges in one transaction, so
restart neither loses nor duplicates work. Watcher checkpoints reuse `consumer_offsets` (the
plan proposed a separate table; one offset mechanism is enough). Gate job kinds stay the four
planned ones: held names' triggers are held-position work, other configured triggers (plan
levels/moves, calendar slots) rank with schedules. The background step runs after protection
and its failure is recorded, never raised. `storage/` reached 13 files, so it splits downward
into `execution/`, `ingestion/` and `signals/` (database, migrations and the status reader stay
at its root). Rejected: a fifth job kind (needs a schema change for no ordering benefit),
triggers calling the gates directly (a crash between them loses or duplicates work), and
keeping storage flat.

## 2026-11-06 - Gates and budgets are durable rows, judged under one write lock

Chosen: dedupe keys, jobs, cooldowns and an append-only transition log in SQLite; one job per
story cohort; deadlines are the source's expiry and are never renewed; leases carry a
generation. Budgets are provider-independent reservations with idempotent operation and
attempt IDs; caps are checked inside `BEGIN IMMEDIATE`; dispatched work stays held until
settled; overspend is recorded and blocks. Approved initial policy: $6/day, $120/month, $1/day
protected for audits/review, 1,000 triage / 40 research / 8 scheduled / 50 audits per day; the
provider request ceiling (2,000/day) is explicit configuration. Rejected: in-memory counters
(reset on restart), clamping an overspend to the cap (hides real cost), releasing dispatched
reservations on timeout (the provider may still bill), and a model client in Phase 1.

## 2026-11-06 - Three-second quotes, account snapshots and stored-evidence admission

The Phase 1 plan requires quotes at most 3 s old; the shipped default drops from 10 s to 3 s
(`quote_seconds`, still owner-configurable up to 30). The account/position snapshot an entry
relies on must be at most 10 s old when the entry is decided, and bounds the submission lease.
Entry evidence is recomputed from stored records only: a proposal names an opportunity or a
legacy diagnostic event by ID, and its provenance is where that record is stored. Numeric facts
come from three explicit templates; everything else abstains. Ineligible opportunities are
retained. Rejected: widening quote age for thin IEX names (admits stale prices; the recording
measures denial coverage instead), a provenance flag on the proposal (a caller-supplied bypass),
and fuzzy or model-based number extraction (non-deterministic, unauditable).

## 2026-11-05 - Group Phase 1 homes under `signals/` and `evaluation/`; CLI moves into runtime

Phase 1 adds data, strategy, gates and watchers, with replay next and triage, research,
experiments and reporting later. Flat, they would push `src/trading_desk/` to about 19
children. Chosen: `signals/` (ingestion, strategy, watchers, gates; later triage/research)
and `evaluation/` (replay; later experiments/reporting), and `app.py`/`cli.py` move to
`runtime/assembly.py`/`runtime/cli.py`, leaving ten root children. The console script
becomes `trading_desk.runtime.cli:main`; owner wrappers call `python -m trading_desk.runtime.cli`.
No root compatibility shims. The writer mutex moves to `runtime/writer_lock.py` and fill SQL
to `storage/fill_store.py` (accounting keeps the arithmetic). Rejected: flat homes (breadth),
moving `broker/`/`execution/` under a parent too (churn without a breadth gain), and shims
(two import paths for one module).

## 2026-11-05 - One shared REST budget with a background lane; ingestion adapters under broker/feeds

Phase 0 gave each REST client its own 150/min budget, so three clients could reach 450/min
against Alpaca's 200. Chosen: one thread-safe 150/min budget per process for all clients,
plus a nonblocking 15/min background lane (news/history) that also draws on it, leaving
execution at least 135/min; background refusals keep their durable continuation. News history
is read one page per call through the SDK's single-request `get` (the SDK's auto-paging hides
the token). Revision identity is the provider `updated_at`. Ingestion adapters live in
`broker/feeds/` (the plan put them flat in `broker/`, which would exceed the 12-file fan-out
cap). Rejected: blocking background admission (could starve the writer's protective reads),
separate per-client budgets, and a priority queue inside the budget (more machinery than one
lane needs).

## 2026-11-05 - Migration history with legacy registration; a separate input journal

Phase 0 databases have no migration history. Chosen: register 001 when the existing schema
matches 001 column-for-column, refuse anything else, and checksum every applied file. New
input goes to an append-only `observations` journal with independent consumer offsets and
hash-addressed raw blobs, keyed by provider revision (first receipt wins; conflicting content
is an integrity error). Rejected: reusing `events`/`acknowledged` (one global ack cannot serve
several consumers, and Phase 0 rows are diagnostic), `executescript` migrations (implicit
commit), and storing raw payloads inline (duplicates and unbounded row size).

## 2026-11-05 - IEX stays; add an entry spread guard; revisit live SIP before Phase 4

On 2026-11-04 and 05, IEX quotes were often stale or wide: about half of the 120-name universe was more than 1% wide on the 05th, against a 2% stop. The owner chose a free entry spread guard now (dk-29a8a33c). The guard denies an entry when the bid/ask spread is too large relative to the stop. It applies on any feed, because real spreads also widen after news. Live IEX remains the feed. Phase 1 recording and replay use free historical SIP (older than 15 min). The $99/mo Algo Trader Plus live SIP is re-decided before Phase 4 freezes limits, consistent with the 2026-11-02 "no SIP until promising" row. Rejected: paying for SIP now, since no evaluated trading happens before Phase 4. Also rejected: raising quote_seconds, which admits stale prices and fixes nothing about spread width.

## 2026-11-04 - Partial fills re-protect; polling is budgeted

Plan section 3 allows "attach compatible protection or flatten" after a partial entry. Flatten alone
turned every partial fill (AMD) into a forced round trip plus a kill. Chosen: cancel the
remainder, confirm terminal, then one GTC OCO exit sized to the filled shares (new `protect` intent
kind); flatten stays the fallback. Rejected: leaving the parent alive (legs only cover the full
quantity, and the entry window must still end) and replacing the parent qty (extra mutation, no
protection gain). Polling: a 150 req/min client budget with GET-only 429 retry, adaptive 2 s/5 s
cadence and no polling of settled intents; a 429 pauses the supervisor, never kills. See GOTCHAS.

## 2026-11-02 — Starting policy (owner-confirmed)

Source: [policy-defaults review](research/2026-11-02-policy-defaults-review.md). This ADR
supersedes the matching rows of plan §7 and the per-fill cost line in the review-changes ADR below.

| Policy | Decision |
|---|---|
| Account size | Model **$25,000** (paper equity set to match; never Alpaca's default balance). Caps become $1,250 intraday / $625 multi-day. |
| Universe | About **100–150** liquid names (S&P 100 plus the most liquid mid-caps), plus SPY and held names. Price filter so one share fits the position cap. Stream quotes only for held names, active opportunities and SPY (Basic plan: 30 symbols); snapshot others at decision time. |
| Market data | **IEX real-time** for the formal epoch, labelled IEX-only. Free historical SIP (older than 15 min) for after-the-fact marking. No $99/mo SIP until a pre-cost result is promising. |
| Cost haircut | **5 bps per fill** primary; 10/15/20 bps sensitivities. Replace with measured slippage when live data exists. |
| Statistical success | Pre-register the minimum detectable effect. Event-level paired comparison (Claude vs rules-only) co-primary with the daily Newey-West series. "Inconclusive/underpowered" is an expected outcome. Primary result is **before** Claude/data cost; break-even equity is reported secondarily. |
| FOMC | No new entries on FOMC days from **13:45 ET to the end of the entry window** (covers the press conference). |
| Earnings calendar | Free API as advisory input; no manual issuer-IR upkeep. Unknown dates block **multi-day holds only**. |
| Long-only | Keep long-only. Add a shadow-only short book on negative-surprise events, with a borrow-fee haircut, to measure what long-only forfeits. |
| Stop/target | 2% / 4% kept, but **calibrate against the week-one recording before the epoch freezes**. |
| Kept as planned | Numerical news coverage, multi-day exposure, minimum hold vs protection, PC outage at close, partial entries during outages, Haiku veto judge, Ollama interface-only, all other Phase 0 limits. |
| Tiny live experiment | **Yes, from month 2:** a small real-money account, tiny positions, same rules and limits, solely to measure real fills (~50–100 fills) and replace the 5 bps estimate. Needs its own phase and explicit live-mode switch; Phases 0–5 stay paper-only. |

To verify in Phase 0: whether the free plan includes the news stream and whether news counts against the 30-symbol cap; whether brackets work with fractional sizes; paper account starting balance.

## 2026-11-02 — Paper-only; reject live mode

**Why:** Phases 0–5 test operations and a preregistered hypothesis with explicit paper
endpoint/account identity. Six months cannot automatically authorize live trading.
**Rejected:** Live credentials or automatic promotion. Optional phase 6 needs a separate owner decision.

## 2026-11-02 — Adopt the seven review changes

| Change | Why / accepted design | Rejected alternative |
|---|---|---|
| 1. Hypothesis and controls | Quantified news, entries after 15 minutes, fixed category holds; same pre-triage opportunities for rules-only and SPY | Unattributed returns or racing headlines |
| 2. Honest validation | Frozen epochs, retained trials, net daily differences/t-statistics and confidence intervals; six months may be inconclusive | Backtest claims, nightly active-prompt edits or time-based promotion |
| 3. Deterministic activity caps | Executor enforces entry count, cooldown, hold, turnover, loss and anomalous-activity kills | Model-managed limits and repeated orders |
| 4. Cost-routed chain | Haiku gatherer, one Sonnet analyst, Haiku veto-only judge; all model/data costs counted | Debate/voting, repeated calls until agreement, initial Opus use |
| 5. Recall-first triage | Graded scores, mandatory bypasses, 5% drop audit, held-out ≥95% recall with uncertainty | Silent binary drops or unvalidated local-model substitution |
| 6. Injection containment | Primary news alone authorizes entries; schema/symbol checks and bounded read tools | Web-text authority, arbitrary broker arguments or shell access |
| 7. Robust data and audit | REST backfill/dedupe, freshness, latency/feed provenance and verbatim model transport records | Stream continuity assumptions or reconstructed prompts as complete audit |

**Cost resolution (superseded by "Starting policy" above: 5 bps per fill primary):** The review says 10–20 bps round trip. The approved plan deliberately
supersedes this with **15 bps on every fill**, 10/20-bps-per-fill sensitivities, including
partial/emergency exits. Preserve raw prices and do not double-charge executable spreads.
The review's early-live and Opus suggestions are not part of the approved phases 0–5.

## 2026-11-02 — Haiku triage over a local LLM

**Why:** The review finds no established financial-headline recall benchmark; Haiku avoids
local hardware/operations burden. Calibrate on labels and audit drops; cost estimates
remain estimates until measured.
**Rejected:** Implementing Ollama now. Keep a provider interface; reconsider only for a
concrete privacy/offline need, equivalent evaluation and a new epoch.

## 2026-11-02 — No news backtests as evidence of edge

**Why:** Model training may include historical outcomes, creating look-ahead contamination.
Use prospective observations and frozen epochs; replay stored outputs to test mechanics.
**Rejected:** Asking today's model about old news and treating returns as an unbiased test.

## 2026-11-02 — SQLite and an audited SDK gateway

**Why:** A local WAL database, mutex and transactions support restart-safe single-writer
state. A separate gateway captures the actual SDK-assembled request/response bodies.
**Rejected:** Distributed infrastructure, unaudited SDK calls, or broker credentials in research.

## 2026-11-02 — Python 3.12 over TypeScript

**Why:** Official Alpaca Python support and one language for execution, replay and statistics;
use uv, Ruff, strict mypy and pytest. Runtime SDK/Pydantic dependencies arrive with their phases.
**Rejected:** Matching sibling TypeScript projects at the expense of the chosen trading/data stack.

## 2026-11-02 — Phase 0 implementation choices

- **Owner diagnostic authority:** Phase 0 fetches a selected real primary Benzinga
  article and requires owner attestation of its numeric category. It cannot submit
  arbitrary local text as primary news. Automated parsing/eligibility is Phase 1;
  every current run is labelled diagnostic, with no LLM dependencies.
- **Ambiguous means reserved:** never retry an order POST, even after a 404 lookup.
  Unknown entries/exits retain their identity and block competing actions. Operator
  investigation is preferable to manufacturing a replacement order after uncertainty.
- **Partial protection:** choose the permitted cancel/reconcile/flatten recovery branch,
  rather than introducing a second OCO protection implementation. Missing or modified
  bracket prices/quantities latch a kill. Exits do not depend on market-data availability.
- **Loss baseline:** persist broker `last_equity` for each exchange session, avoiding
  a late-start baseline that ignores losses. Limits use $25k modelled capital; net loss
  includes fill haircuts. Deposits/corporate actions require owner reconciliation.
- **Writer ownership:** global account-scoped Windows mutex, WAL/FULL SQLite, one
  synchronous writer, bounded read-only SDK stream queue and REST reconciliation.
  SDK 0.44.0 private transport hooks are covered by adapter tests. No service process
  is launched by implementation; owner scripts run in the foreground.
- **Operational activation:** empty expected account UUID and missing keys fail closed.
  Ship a 120-name candidate universe for owner review, not a claimed current index list.
  Unknown earnings/calendar coverage blocks multi-day holds only. Owner verifies FOMC
  dates and entitlement before operation. A logon task is owner opt-in and not installed
  or started by implementation; unattended burn-in remains Phase 5.

_Living doc — refresh with /project-docs when it drifts._
