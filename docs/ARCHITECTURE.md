# Architecture

Phase 0 execution is implemented and live-proven on paper. Phase 1 (ingestion, eligibility,
gates, watchers, recording and replay) is implemented and offline-tested; see the Phase 1
sections below. Triage, research and the control books in the data flow remain future design.
Authority: [approved plan](plans/2026-11-02-build-plan.md),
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
opportunities, including drops/vetoes. Charge 5 bps per fill, with 10/15/20-bps sensitivity,
and all model/data overhead. Nightly review proposes a new epoch without editing the active one.

## Delivered Phase 0 execution

`runtime/assembly.py` binds a local state directory to one expected paper account. A Windows global
named mutex keyed by account (`runtime/writer_lock.py`) serializes writers even across worktrees. SQLite WAL uses
FULL synchronization and immediate transactions. The portable non-Windows fallback
locks the state directory; Windows is the supported deployment target.

The executor fetches fresh account, positions, nested orders, calendar and IEX quote,
then rechecks all configured limits. Quote checks (`quote_reasons`) deny crossed or zero
books, stale/future timestamps, and a bid/ask spread above `max_spread_stop_fraction`
(default 0.125) x `stop_pct`, i.e. 0.25% of ask with the 2% stop; like quote age, these
denials raise before any intent is saved and consume no daily allowance. Integer sizing takes the minimum of position,
stop-risk, gross, turnover, cash and buying-power capacity. Pending reservations count
against capacity; rejected submissions consume the daily allowance. The loss baseline
is broker previous-session equity, persisted by exchange date; haircut costs contribute
to the net loss halt. Modelled capital is capped at $25,000, never broker default buying
power; lower actual equity tightens position/risk/gross caps. Turnover also respects the
persisted start-of-session equity. Submission carries a validation expiry bounded by
quote freshness, proposal expiry, session cutoff and the FOMC cutoff; the adapter checks
it immediately before POST, after its account and asset reads.

The durable sequence is `prepared -> submitting -> broker status`; exceptions leave
`unknown`. Recovery looks up the original client ID and never repeats the POST. A
missing lookup leaves the reservation and blocks entries. The same rule applies to
emergency reductions. Cancellation must become terminal and actual quantity must be
re-read before any replacement exit. Account-wide snapshots detect manual positions,
unknown orders and fill/quantity discrepancies. Explicit reset requires clean reconciliation.

Order updates arrive on a read-only SDK thread; a bounded queue transfers them to the
single writer. REST polling reconciles even without stream updates. Cumulative fills
produce append-only quantity/notional deltas and a 5-bps cost once (`accounting/fills.py`
decides, `storage/execution/fill_store.py` persists in the caller's transaction); duplicate/older
updates cannot reverse a fill. Revisions to already-booked notional halt for recovery.

Parent cancellation deadlines, first-fill time, five-second partial protection deadlines,
holding deadlines and flat timestamps persist. Full fills require matching-price,
matching-quantity broker stop and target legs. Missing protection cancels/reconciles and
flattens; both legs filling causes short-cover recovery. Reduction remains available
without a quote feed. Unconfirmed cancellation or an ambiguous exit blocks a competing
exit. Removing protection during a reduction latches a kill until an owner reset after
reconciliation, unless a working closing-side exit covers the full held quantity (checked
per refresh, bounded by `EXIT_GRACE`, 10 minutes); session-close and emergency exits in
flight are therefore not protection-recovery kills. Stop requests preserve broker protection; kill requests
persist and cancel working entry parents, while explicit close requests flatten.

Partial entry fills (`execution/partial.py`): when the five-second protection deadline
passes with part of the parent filled, the executor cancels the unfilled remainder (which
also cancels the bracket legs), waits for the parent to turn terminal, re-reads the position
and submits one `protect` intent, an OCO take-profit/stop sized to the filled shares at the
entry's levels (`execution/intents.py` builds it, beside the entry and exit builders; `contracts/execution.Intent.kind` is
`entry`, `exit` or `protect`, and `client_id_for` derives every client order ID). One attempt
per entry: a rejected or ambiguous OCO, an unacknowledged cancel past the 30-second grace,
a fractional fill or a changed position falls back to kill and flatten.

Supervision (`runtime/supervisor.py`) ticks until stopped. `run` also accepts an `until`
predicate checked after each completed tick and a `deadline`; reaching the deadline first
is a failure. Order-update streams are drained as domain `Order`s (SDK translation stays
in `broker/`). The daily-loss halt and start-of-session equity bookkeeping live in
`execution/loss.py`; session dates come from `contracts/events.session_day`.

Owner flows live in `runtime/paper_check.py`, not the CLI. `paper_check` runs the read
probes (recovery check, clock, calendar, quote, news), and with `--submit` admits the
attested diagnostic event, enters, then supervises with `ProtectionWatch` as `until` and a
five-minute deadline: success is filled-and-protected (bracket legs, a `held` stop, or the
partial-fill OCO) or unfilled-and-flat; a kill or timeout fails and the broker-side
protection stays in place. `close_all` kills, reduces each position and `await_flat` polls
the broker for up to 30 seconds until flat. Diagnostic reads beyond the trading interface
sit behind the `Diagnostics` protocol in `broker/base.py`.

## Phase 1 ingestion (wired only into the supervised signal step; `start` does not run it)

Background reads use a `BackgroundLane`: at most 15 starts per minute, each also taken from the
shared budget, nonblocking (a refusal raises `BudgetDeferred` before sending and the durable
continuation stays). Execution therefore keeps at least 135/min. Stream threads and the one
backfill thread (`runtime/ingestion.Fetcher`) only enqueue; `runtime/ingestion.Ingestion.step`
runs on the writer, persists, and never waits on the network.

News recovery (`signals/data/news.NewsRecovery`): the stream's first subscription
acknowledgment after each (re)connect fixes the handoff instant. A new generation resumes an
interrupted pass (durable bound and page token) or starts one over `[cursor - 5 min, handoff]`
(26 h lookback on first start). Each REST page and its next token commit together; the cursor
moves only when a pass ends. The final page drains the stream first (generation barrier) and
marks `caught_up` in the same transaction, closing open gaps with evidence. While caught up, the
cursor follows the stream at most once a minute. Disconnect, queue overflow or a persistence
failure invalidates readiness, opens a gap and starts a new generation. Stream items are
journaled as drained, so a stream receipt beats a later REST copy of the same revision. The
same revision with different content keeps the first and records a closed loss gap.

Market data: `signals/data/subscriptions.select` streams SPY and held names first, then
earliest-expiring opportunities (symbol tie-break), capped at 30; omitted names use
decision-time snapshots, and mandatory names over capacity flag degraded coverage (block new
entries). Changes unsubscribe before subscribing. IEX quotes and one-minute bars are streamed
(bars carry volume). Market-stream disconnects stay visible as gaps, closed only with a "not
recovered" note. `signals/data/freshness.readiness` combines news state, gaps, market connection
and selection, independent of the executor's reconciliation `ready` flag.

## Phase 1 eligibility and execution revalidation

`signals/strategy/opportunities.OpportunityBuilder` consumes the journal (consumer offset
`strategy`) on the writer. Each news revision is parsed by `news_facts.parse` (earnings actual
vs estimate, guidance old -> new, analyst price target from -> to; anything ambiguous abstains)
and becomes one immutable `Opportunity` per symbol under the strategy policy version, with its
facts, reasons and policy hash; facts, opportunities and the offset commit together. Timing
(`eligibility.timing`) uses actual sessions and the story's earliest publication and first
receipt among revisions durable by the revision's write time (the observation cutoff):
regular session = publication + 15 min, research-only if first receipt is over 5 min late;
pre-market/overnight = published within 18 h of the next open and received by 09:35 ET,
eligible from 09:45 ET; expiry = eligible + 15 min, exclusive; nothing eligible at or after
close - 45 min or (FOMC days) 13:45 ET. Only approved providers (`benzinga`) on the authenticated
Alpaca news feed, inside the universe, with numeric facts and no open news gap, are eligible.
Ineligible opportunities are kept with reasons (`excluded` disposition) for cohort accounting.

`Executor.enter` recomputes evidence at the boundary (`execution/admission.admit`): the
proposal's `event_id` is looked up in the opportunity store (Phase 1) or the legacy diagnostic
events (owner-attested paper-check); provenance is where it is stored, never a caller flag. An
opportunity must be eligible, for the same symbol, inside its window, and multi-day only when
allowed. The account snapshot from the entry's refresh must be at most 10 s old after the
calendar and quote reads; quotes at most 3 s. `submit_before` is the earliest of proposal
expiry, opportunity expiry, quote expiry, account-snapshot expiry, the entry cutoff and the
FOMC cutoff. Nothing in Phase 1 proposes automatically.

## Phase 1 gates and budgets

`signals/gates/deduplication` turns an eligible opportunity into a `primary_news` job request
keyed by story cohort (one job per story and session, whatever the revisions), with a 60-min
per-symbol cooldown; triggers use their trigger ID (slice 6). `storage/signals/gate_store.offer`
commits dedupe acceptance, job and cooldown in one unit, or records the suppression with its
source and reason. Priority (`priority.RANK`): held positions, primary news, schedules, audits;
ties by due time, then creation sequence. Protective and reconciliation work never enters the
queue. Jobs move pending -> leased -> completed/failed, or expired at their deadline (the
source's own expiry, never renewed). A lease carries a generation; only the current, unexpired
lease can finish its job, and a lapsed lease is recovered by the next lease call.

`signals/gates/budget.Budgets` reserves before dispatch, records each provider attempt
(retries included) against a daily request ceiling, settles the actual cost once, and releases
only never-dispatched reservations; dispatched-but-uncertain work stays held. Caps are
inclusive: $6/day (non-audit/review kinds stop at $5, keeping $1 protected), $120/month and
per-day counts (1,000 triage, 40 research, 8 scheduled, 50 audits). Buckets are the New York
session day and its month. Usage is summed inside `BEGIN IMMEDIATE`, so separate connections
cannot both pass a cap. An actual cost above its reservation is recorded and blocks further
admission for the month. Phase 1 dispatches no model work; the executor never consults budgets.

## Phase 1 watchers and supervised integration

`runtime/supervisor.run` takes an injectable `clock` and an optional `background` step. Each
cycle drains order updates, honours kill requests, runs `Executor.tick` and writes the
heartbeat before any background work; a background exception is recorded (`signals_error`
activity and metadata) and the loop continues, so ingestion failure never stops protection.

`runtime/pipeline.SignalPipeline.step` is that background step: ingestion persists, the
strategy consumer builds opportunities (an eligible one offers its `primary_news` job inside
the same transaction), `signals/watchers/runner.Watchers` consumes journaled market
observations (consumer `watcher:market`), the executor's reconciled view and due schedule
slots, then the trigger outbox is handed to the gates (offer and acknowledgment in one
transaction, deduped by trigger ID), expired jobs are recorded, subscriptions follow held
names and active opportunities, and health keys are published to metadata. Watchers are pure:
levels fire once per crossing and re-arm after a reset band and cooldown; moves need streamed
IEX one-minute bars with window coverage and volume (quotes never stand in); position/order
changes become held-position work; schedule slots (morning plan 09:00, hourly, end of day close
+ 15 min, earnings and FOMC from the calendar snapshot) are recorded `fired` or `missed` once.
Triggers are `informational`: the executor admits only stored opportunities or diagnostic
events, so no watcher, schedule or job can create exposure. Held names' triggers rank as
held-position work; other configured triggers rank with schedules.

The morning plan (`signals/strategy/daily_plan`) is a dated owner file naming a watchlist,
levels and move rules; risk fields anywhere, another session, expiry or symbols outside the
universe (plus SPY) are rejected. Calendar snapshots (`signals/data/calendars`) are
provider-neutral owner imports with source, retrieval time and coverage; outside coverage is
`unknown`. `006_watchers.sql` holds watcher state, the outbox, schedule slots and input
snapshots; watcher checkpoints reuse `consumer_offsets`. `status` reports executor `ready`
and `ingestion_ready` separately, plus feed status, open gaps, pending jobs and the oldest due
job, queue depth, subscription omissions and budget pressure (read via
`storage/status_reader.py`).

## Phase 1 recording

`record-day --session D --plan P` (`runtime/record_day.py`) opens the normal account-bound
desk (`runtime/assembly.open_desk`, so a second writer is refused), validates the dated owner
plan, and starts or resumes the session's capture (`evaluation/replay/recorder.Recorder`): in
one transaction it writes the logical state (`storage/recording_store.logical_state`: every
behaviour-relevant table, news observations included, market observations and capture rows
excluded) to `initial-state.json` and records the journal position. The executor runs over a
`RecordingBroker`, which appends every call (operation, canonical arguments, invocation and
completion time, typed result or a redacted `describe_error` failure) to `broker_calls`; the
order-update drain is recorded the same way. The supervisor's clock is the recorder's cycle
clock: each cycle start (and any kill request) becomes a marker, and a resumed capture adds a
`restart` marker, so replay can drive the same loop. Ingestion runs in the background step and
REST budget counters are published each cycle. Nothing proposes entries.

`record-day --finalize DIR` runs after the close plus more than 15 minutes: historical SIP
bars for every observed symbol (and SPY) are appended as `enrichment` with their actual
retrieval time (`evaluation/replay/enrichment.enrich`; unavailable entitlement is reported,
not substituted), then the export (journal rows from `IngestionStore.rows`, gaps touching the
capture from `FeedStore.gap_rows`, in the format owned by `evaluation/replay/artifacts.py`) writes
`events.jsonl` (live observations by durable sequence, plus gap records), `broker.jsonl`,
`sip-enrichment.jsonl`, `payloads/<sha256>` and finally `manifest.json` (schema/code/lock/config
hashes, feeds, coverage, artifact hashes). Every hash is re-verified; the capture is marked
`complete` or `incomplete`. A crash leaves the capture `capturing`; any manifest written before
finalization says `complete: false`. `latency.json` (`evaluation/replay/latency.summarize`)
reports publication-to-first-receipt, revision-to-receipt, receipt-to-durable-write (target
p95 < 1 s, reported met or not), gap durations, quote age/spread by feed, subscription
omissions and REST waiting; routing and queue delay are reported as not estimable.
`007_recordings.sql` holds capture sessions, broker calls and the artifact inventory.

## Phase 1 offline replay

`replay --fixture DIR [--output DIR]` branches in `runtime/cli.py` before any credential
loading. `evaluation/replay/fixture.load_fixture` verifies every manifest hash (and refuses a
newer schema); labelled `overlays/<label>.jsonl` add synthetic observations without editing the
capture. `runner.replay` refuses outbound sockets, needs a new or empty scratch directory
(default `state/replays/<capture>-<time>/`, never the live database), restores
`initial-state.json`, reserves the journal sequence at the boundary
(`IngestionStore.continue_after`; inputs are re-journaled by `IngestionStore.restore` and
`FeedStore.restore_gap`), and splits the recorded
markers into process lifetimes at `restart`. Each lifetime gets a fresh `Executor` over a
`RecordedBroker` (responses matched by operation, canonical arguments and occurrence; an
unrecorded call raises `ReplayMismatch`, a recorded failure is re-raised with its HTTP status)
and the same `runtime/pipeline.build_pipeline` stack without ingestion, driven by the real
`supervisor.run` on a `VirtualClock` of the recorded cycle times. In each cycle's background step
the inputs persisted before the next recorded cycle are journaled with their original times
(gap opens and closes at their own times), then the pipeline runs; an input written more than
60 s after the cycle that would see it is refused as look-ahead. SIP enrichment never enters
operational replay. The output (`replay-output.json`) is the compared tables of the final state
(intents, orders, fills, activity, offsets, gaps, facts, opportunities and dispositions, gate
rows, outbox, slots, watcher state), the broker-call accounting and the latency summary; with
the capture's own run identity it is byte-stable across runs. A fixture's `expected.json` is
its golden. The checked-in synthetic day (`tests/fixtures/scenarios/synthetic-day`, built by
`tests/unit/synthetic_day.py`) covers a partial fill and its OCO protection, duplicate and revised
news, a reconnect gap, the five-minute late-receipt boundary, a level trigger inside a
cooldown, an SPY move, a process restart, a stale-quote overlay and the session-close exit.

## Phase 1 storage (delivered so far)

`storage/migrate.py` runs on every `Database` open. `schema_migrations` records version,
file name and a line-ending-normalized sha256. A database without history that matches the
001 schema exactly (the Phase 0 layout) has 001 registered, never re-run or rewritten; any
other unhistoried schema, a newer version or an altered applied file is refused. Each later
migration and its history row commit in one `BEGIN IMMEDIATE`, statement by statement.

`003_opportunities.sql` adds `news_facts` (revision x parser version), `opportunities`
(revision x symbol x policy version) and append-only `opportunity_dispositions`; identical
rewrites are no-ops, changed content raises.

`004_gates.sql` (dedupe, jobs, cooldowns, transitions) and `005_budgets.sql` (reservations,
attempts, overspend) back the gates and budgets above.

`002_ingestion.sql` adds the input journal. `observations` is append-only with a monotonic
`seq`, stable `event_id`, run/correlation IDs, source/feed, event/receipt/durable-write times,
a payload hash, an optional raw-blob hash and the normalized payload. `news_revisions`
holds one row per provider/article/revision with its original first receipt; the same
revision with different content raises. `consumer_offsets` are per-consumer checkpoints that
never move backwards or past the journal (`events.acknowledged` stays legacy-only).
`feed_state` (cursor, generation, recovery bound, continuation, status) and `feed_gaps`
(cause, recovery evidence, unresolved coverage) back reconnect recovery. Raw payloads are
fsynced hash-addressed files under `state/blobs/` written before their row commits.
`MarketObservation` labels feed (IEX/SIP), purpose (live/enrichment) and event, acquisition
and availability times; SIP is enrichment only and must be strictly older than 15 minutes,
and only a live IEX quote converts to the executor's `Quote`.

Content identity: every stored `payload_hash`, `content_hash` and content ID, and the canonical
JSON of recorded calls and fixture lines, comes from `contracts/content.py` (`canonical_json`,
`content_hash`); `IntegrityError` (same identity, different content) lives there too. News
content and raw-payload hashes keep their original spaced JSON form (`spaced=True`) so dedupe
against stored revisions still matches. Artifact byte hashes live in
`evaluation/replay/artifacts.py`.

Layer direction: `signals/` imports `contracts/` and `config/` only. Its consumers take the
narrow store protocols in `signals/stores.py` (unit of work, journal consumer, feed ledger,
opportunity/watcher/budget ledgers) and the feed seams in `contracts/feeds.py` (feed names,
`BudgetDeferred`, `TokenExpired`, stream signals, provider protocols); `runtime/` wires the
concrete `storage/` stores and `broker/feeds/` adapters. `tests/unit/test_dependency_direction.py`
guards it.

Request budget: one thread-safe `broker/throttle.py` `RequestBudget` per process (150 requests
per minute, created in `runtime/assembly.py`) is shared by the trading, news and market-data
clients; every attempt, GET retries included, takes from it. GETs (never POST/DELETE) retry on
HTTP 429, honouring `Retry-After`. Loops that poll
(supervision, `await_flat`) share `RateLimitStreak`: a surfaced 429 pauses 2-32 s with
exponential backoff (supervision gives up after 10 in a row) and never kills, because a
429 is refused unprocessed and the next tick re-reads broker truth.

Phase 0 only authorizes explicit owner diagnostics using fetched primary Benzinga news
and owner numeric/category attestation. There is no automated strategy activation.
See [runbook](RUNBOOK.md). Phase 0 closed on 2026-11-05 with live paper evidence
(credentialed paper check and post-refactor re-check).

_Living doc — refresh with /project-docs when it drifts._
