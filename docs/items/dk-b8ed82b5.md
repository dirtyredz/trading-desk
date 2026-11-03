---
id: dk-b8ed82b5
type: feature
created: 2026-11-02
status: todo
since: 2026-11-02
area: delivery
priority: P2
rank: t
parent:
fixes: []
blocked_by: [dk-10d5bdfe]
relates: []
---
# Implement Phase 1 — Watchers, durable gates, recording and replay

Source: docs/plans/2026-11-02-build-plan.md, section 3.

1. Add price/news/order streams and REST reads through the official SDK.
2. Add news backfill, durable cursors, freshness checks and deterministic numeric eligibility.
3. Add level, market-move and schedule watchers; initially use a checked-in morning-plan fixture.
4. Add persistent deduplication, priority and budget machinery.
5. Record a genuine market day and establish the replay fixture.

On every news connection or reconnection:

- Subscribe and buffer incoming messages.
- REST-backfill from the last durable cursor with an overlap window.
- Exhaust pagination and merge buffered/backfilled revisions idempotently.
- Advance the cursor only after persistence.
- Keep entries paused until catch-up completes.

The REST endpoint exposes time bounds and pagination; retain article revisions rather than overwriting previously observed text. [Alpaca news REST API](https://docs.alpaca.markets/us/reference/news-3)

Store provider article ID, publication time, update time and receipt time separately. Use source IDs plus a deterministic story fingerprint to suppress reprints and updates. Conservative suppression may miss a distinct event; record every suppression and audit it before adding fuzzy matching.

Default timing policy:

- Earliest entry is publication plus 15 minutes.
- Pre-market/overnight news becomes eligible no earlier than 09:45 ET.
- Opportunity expiry is 15 minutes after its calculated eligible time.
- Regular-session headlines first received more than five minutes after publication are research-only.
- Overnight news may enter the morning cohort if published within 18 hours and recovered by 09:35 ET.
- At order submission, require a quote no older than three seconds and a reconciled account snapshot no older than ten seconds.
- Invalid/future timestamps, unresolved stream gaps or excessive clock drift block entries.

These are versioned initial assumptions to measure during the first week.

Only events authenticated through the primary Alpaca news adapter, with an approved source—initially Benzinga—may authorize new exposure. Price moves, calendars, clock ticks and web pages may trigger research or risk reductions, but cannot independently authorize entry.

The common hard-number parser accepts explicit, comparable numbers for earnings surprises, guidance changes and analyst target/rating actions. Unknown units, mismatched periods and ambiguous numbers produce an abstention.

Watchers cover:

- Validated per-symbol morning levels.
- Large price/volume moves.
- SPY and market-wide movement.
- Broker order/position changes.
- Morning plan, hourly checks and end-of-day review.
- Earnings and Fed events.

Use Alpaca’s session calendar; use the official Fed schedule and a versioned earnings schedule sourced from issuer investor-relations pages initially. Record retrieval/verification times. Unknown earnings dates remain unknown rather than being inferred by a model. [Federal Reserve calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)

Priority is deterministic: protection/reconciliation first, held-position events next, then eligible primary news, scheduled work and audits. Protective execution never depends on Claude budget.

**Acceptance:** reconnect/backfill loses no fixture articles; revisions remain observable; restart resumes jobs/cooldowns; stale events cannot become fresh entries; clock/calendar events cannot create entry authority. Week-one reporting exposes news delivery latency and feed gaps.

**Fast gate:** add gates, watcher routing, eligibility and the recorded-day replay; total target remains under 60 seconds on devpc, without network calls.
