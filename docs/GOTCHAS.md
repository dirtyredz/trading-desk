# Gotchas

These are design constraints seeded from the supplied [2026-11-02 review](research/2026-11-02-architecture-soundness.md)
and [approved plan](plans/2026-11-02-build-plan.md), not newly verified broker guidance.
Reconfirm entitlements and broker rules when implementing connectivity.

- **Stale PDT advice:** The supplied review records Alpaca's removal of the $25k PDT
  restriction on June 4, 2026. FINRA firm transition dates differ; intraday margin rules
  still apply. Do not code the old PDT threshold as the experiment's governing limit.
- **No Alpaca cash account:** Use `max_margin_multiplier=1` for the intended no-leverage
  configuration and enforce unlevered capacity in the executor; a margin account's
  displayed buying power is not permission to borrow.
- **Optimistic paper fills:** Paper models no latency slippage, impact or queue position.
  Use 5 bps per fill (10/15/20 sensitivity), recorded executable quotes and full operating
  expenses; broker paper equity alone is not net experiment performance.
- **IEX stream limit:** The plan records a 30-symbol Basic limit. Budget up to 25 owner
  active/held stocks plus SPY, checking the actual union. The broader 120-name universe
  uses decision-time snapshots, not a 120-symbol stream. IEX is not consolidated SIP;
  label the feed, verify entitlement and never silently substitute delayed data.
- **devpc off at close:** Local jobs cannot flatten while the PC is down. Preserve broker
  protection and record a strategy breach; an independent always-on supervisor is required
  before promising outage-resistant closure. Stops cannot cap overnight gaps.
- **LLM look-ahead:** Historical news may be inside model training. Forward observation
  tests the hypothesis; replay stored outputs tests mechanics, not reproducible inference.
- **Partial-fill protection:** Bracket legs activate after full parent fill. Persist the
  five-second deadline; cancel, await terminal state and reconcile before protection/flatten.
  Restart logic does not remove an outage-time gap. Both bracket exits can fill in extremes.
  Resolution of the partial itself: see the AMD entry below.
- **Bracket legs rest as `held` (2026-11-04 AMGN incident):** a filled bracket's stop leg has status `held`, take-profit `new`. Protection checks must accept `held`/`pending_new` as live or the desk kills a healthy position and `reduce()` cancels its stop. Cancelling one OCO leg cancels its sibling, so the next cancel is refused (APIError): `reduce()` tolerates refused cancels (activity `cancel_refused`) and re-reads the book before submitting the exit. CLI failures now print `Type: HTTP status broker-message` (redacted, 200 chars) via `broker/errors.py`.
- **Partial entry fills stay protected (2026-11-04 AMD incident):** AMD filled only partly; the 5 s
  protection deadline fired, `reduce()` cancelled the parent (which cancels its legs at Alpaca,
  all `canceled` within the same millisecond) and sold the filled shares at market, killing the desk.
  Bracket legs are sized for the full parent so they never protect a partial. Now
  `execution/partial.py` cancels the remainder, waits for terminal state, and submits one
  `protect` OCO (GTC take-profit + stop at the entry's levels) sized to the filled quantity.
  Fallback to kill and flatten when: the OCO is rejected/ambiguous, the cancel is not
  acknowledged within 30 s of the deadline, the fill is fractional, or the position changed.
  Reconciliation tolerates the unprotected partial only inside that 30 s grace.
- **429 and polling cost (2026-11-04 AMD incident):** the supervision loop ran a tick every 1 s,
  each tick doing two full reconciles that looked up every historical intent (two GETs each):
  ~24 requests/tick at four stored intents, exhausting 200/min in about a minute and crashing the
  loop. Now: settled intents (terminal and closed/unfilled) are never polled; the nested order
  read is one GET once the broker ID is known; the calendar is read once per day; one account read
  per refresh; a tick reconciles twice only after it acted. Cadence is 2 s while exposure or
  working orders exist, 5 s idle (`Executor.poll_interval`). `broker/throttle.py` caps each REST
  client at 150 requests/minute, retries GETs (never POST/DELETE) up to 3 times on 429 honoring
  `Retry-After`/`X-RateLimit-Reset` (cap 20 s), and the supervisor pauses 2-32 s and continues on a
  surfaced 429 (activity `rate_limited`, `ready` 0), giving up after 10 consecutive. A 429 never
  kills: it is refused unprocessed and each tick re-reads broker truth.
- **Clock and reconnect traps:** Store aware UTC; derive sessions in New York. Use actual
  half-day closes, REST backfill and dedupe; neither receipt time nor a later article revision
  may rewrite the original observable timeline.
- **SDK permissions:** `allowed_tools` alone is not a tool-inventory restriction or OS sandbox.
  Disable ambient tools/settings; worker has no broker key, shell or 1Password token.
  Missing dedicated API credentials must fail, never fall back to a subscription.
- **Audit and secrets:** Preserve actual requests, invalid responses and streaming fragments,
  but never auth headers or credentials. Failed persistence blocks research-driven entry.
- **Python style hook:** The global `style-stop.js` does not yet run Ruff. Run the explicit
  fast gate; configuration alone does not make the Stop hook enforce Python style.

- **`executescript` commits first:** Python's `sqlite3.executescript` issues a COMMIT before
  running, so a migration run through it cannot roll back. `storage/migrate.py` splits files
  with `sqlite3.complete_statement` and runs each statement inside `BEGIN IMMEDIATE`. Keep
  migrations free of `PRAGMA`/transaction statements. Migration checksums normalize CRLF so a
  Windows checkout does not look "altered"; never edit an applied migration, add a new one.
- **SDK auto-pagination hides tokens:** `NewsClient.get_news` and the bar/quote getters follow
  `next_page_token` internally, so a crash would lose the position. `broker/feeds` calls the
  SDK's single-request `get(path, fields)` built from the official request models instead.
- **Silent stream reconnects:** alpaca-py's `_run_forever` reconnects without telling the caller.
  `broker/feeds/stream_thread.SignalHooks` overrides private `_start_ws`, `_dispatch` and `close`
  (alpaca-py 0.44) to emit connected/disconnected signals; re-test on SDK upgrades. Only the first
  subscription acknowledgment after a connect counts; later acks are subscription changes.
- **Queue overflow is data loss:** stream queues are bounded (1024). Overflow is signalled after
  the surviving items and restarts news recovery up to now; for market data it is a recorded,
  unrecoverable loss. Never treat a drained queue as complete after an overflow signal.
- **Unrecoverable revisions:** the provider's history may not expose every intermediate revision,
  and whether news `start`/`end` filter by creation or update time is unverified (results sort by
  update time). A revision seen only on a dropped stream may be gone for good; coverage reports
  must not claim it.
- **Background backoff:** a refused background start waits 4 s; other fetch errors back off
  2, 4 ... 60 s. 429 sleeps happen on the backfill thread, never the writer.
- **Stream symbol limit:** the 30-symbol Basic limit is assumed to apply per symbol across quotes
  and bars, and the news stream is assumed not to count. Unverified until owner recording.
- **Single asyncio loop in tests:** `tests/unit/conftest.py` hands out one loopback socketpair, so a
  test may run only one `asyncio.run`.
- **Expiry is not renewable:** an opportunity's window comes from the story's first publication
  and first receipt. A later revision, a REST re-read or a restart never moves it; a revision
  of a late story stays research-only. The window end is exclusive.
- **Quote age is 3 s now:** thin IEX names often deny as stale; that is measured during
  recording, not widened. The account snapshot must also be under 10 s old at decision time,
  so slow calendar/quote reads can deny an otherwise valid entry.
- **Missed slots stay missed:** a schedule slot found after its 15-minute grace (restart,
  outage) is recorded `missed` with no work; a trigger reaching the gates after its deadline is
  suppressed (`deadline already passed`). Nothing is renewed.
- **Moves need bars:** move rules read streamed one-minute IEX bars only; with too few bars
  in the window (coverage) or too little volume nothing fires. Quotes never imply volume.
- **Background step is best-effort:** it runs after the tick; an exception is recorded as
  `signals_error` and retried next cycle. Health shows it; protection does not wait for it.
- **Delayed-data look-ahead:** historical SIP is available only after a delay; a replay that
  used it as if live would know prices the desk could not have known. SIP rows are
  `enrichment`, exported separately and ignored by watchers and quotes.
- **Recording finalization timing:** `--finalize` before close + 15 min skips SIP (reported
  "not yet available"); run it again later. Missing SIP entitlement is reported in coverage.
- **Initial state carries news history:** the boundary dump includes every journaled news
  observation (foreign keys need them); it grows with the journal until pruning exists.
- **Replay gap timing is approximate:** gaps open at their recorded start (a stream-thread
  time, possibly a cycle earlier than the writer persisted them). A news revision written in
  that sliver can replay as gap-denied. Gap rows carry no persistence time yet.
- **Synthetic fixture follows the repo config:** `test_replay` replays the synthetic day with
  `config/paper.toml`/`universe.toml`/strategy/gates. Changing those (or any behaviour) shifts
  the golden: rerun `python -m tests.unit.synthetic_day tests/fixtures/scenarios` and review the
  diff of `expected.json`. Fixture files are `-text` in `.gitattributes` so hashes survive
  Windows checkouts.
- **Two JSON forms are hashed, on purpose:** news `content_hash`/`raw_hash` use
  `canonical_json(..., spaced=True)` (the `json.dumps` default separators they were first
  stored with); recordings and fixture lines use the compact form. Switching either changes
  stored hashes, so dedupe against existing rows or fixtures would fail.
  `test_content_identity.py` pins both.
- **Replay output must be new:** `replay --output` refuses a non-empty directory; every run
  gets its own scratch database.
- **Older code on a migrated database:** Phase 0 code still opens a database with 002+ tables
  (it only runs `CREATE TABLE IF NOT EXISTS` for 001), so rolling back the code is safe; the
  newer code refuses a database whose history names a migration it does not ship.

## Phase 0 operations

- **Credentials:** expected 1Password item is `Trading/Alpaca Paper`, fields `api-key`
  and `secret-key`. `config/paper.env.example` contains references; copy to ignored
  `.env` and use `Test-PaperBroker.ps1 -EnvFile .env`. No credential fallback exists.
  Missing keys fail even DryRun; neither the agent nor DryRun reads 1Password.
  `-EnvFile` references go through `scripts/owner/vault-launcher.ps1` (vault-exec / vault broker, no `op`, no prompt);
  a vault-exec failure ends the run `FAILED (exit 1)` naming the code (`POLICY_DENIED` = Trading vault not in the service-account scope).
- **Account:** fill in `expected_account_id` with the paper UUID. Live mode and alternate
  endpoints fail validation. State binds to that UUID; use a fresh directory for another
  account. Set the paper balance to $25,000 before initial acceptance.
- **SDK boundary:** pinned alpaca-py 0.44.0 uses private `_retry`/`_session` hooks for
  zero POST retries, bounded transport timeouts and no ambient proxy credentials.
  Nested lookup is necessary to inspect bracket legs. Test these hooks on SDK upgrades.
  The SDK imports deprecated `websockets.legacy`; the unit gate reports that warning.
- **No implicit repair POST:** even a lookup returning 404 does not prove a timed-out
  submission failed. The reservation stays unresolved until broker evidence or owner
  investigation settles it; do not delete state or manufacture a new client ID.
- **Calendar:** FOMC days must be configured; no entries from 13:45 New York on listed
  days. Unknown earnings/coverage blocks multi-day holds only. Multi-day diagnostics
  require verified coverage and three actual exchange sessions. The CLI defaults to
  intraday. No current FOMC dates or earnings claims are invented in shipped config.
- **Polling and outages:** the five-second deadline is persisted and checked each loop,
  not a network latency guarantee. Slow broker requests, downtime and an offline PC can
  extend exposure. Full-fill protection and cancellation races need paper validation.
- **Conservative recovery:** manual/unmatched positions halt entries; unknown long
  positions require explicit owner close. Fractional discrepancies halt for owner
  recovery. Both-exit short exposure is covered only after confirmed cancellations.
  Removing bracket protection for a reduction no longer latches kill while its exit is in
  flight (2026-11-06): a working, non-terminal closing-side exit order whose remaining open
  quantity covers the whole held position (re-checked each refresh, so after a partial fill
  too) stands in for protection, for 10 minutes (`EXIT_GRACE`) from the exit's creation.
  `reduce()` also skips the check for its own symbol during its post-cancel refresh, because
  the exit is submitted only after the cancels settle. A rejected/cancelled/expired,
  short-covering, wrong-side or absent exit, or one still working after the grace, latches
  as before; reset only when reconciled.
- **Stop versus kill:** stopping supervision does not flatten. A kill request file is
  durable even if credentials are absent; every subsequent assembled executor consumes
  it before permitting entries. Status is read-only; stale heartbeat is unhealthy.
- **Entitlements:** REST IEX/news reads are checked by the owner script. News stream
  inclusion and symbol-count rules remain unverified until keys exist. All orders use
  whole shares; fractional bracket support is not assumed or exercised.
- **Clock skew vs broker timestamps:** quote freshness compares broker `quote.at` with
  this PC's clock. A PC running behind (seen ~0.75 s) makes a fresh quote look future-dated.
  `clock_skew_seconds` (default 2, max 5) tolerates that; stale age is still capped by
  `quote_seconds`. Denials name the failed check and numbers. Check with `w32tm /stripchart`.
  Thin IEX symbols can also be genuinely several seconds old.
- **Spread guard:** entries are denied when (ask-bid)/ask exceeds `max_spread_stop_fraction`
  x `stop_pct` (0.25% by default); IEX top-of-book is often wide, so many names deny.
- A paper-check retry of the same news ID after a denied entry must not collide: the refetched
  Event differs from the stored one only in `received_at` (fetch time). `runtime/paper_check.py` uses
  `EventStore.admit`, which reuses the stored original (first receipt wins for the 15-minute /
  24-hour eligibility); any other difference still raises "event ID collision". `put` stays strict.
  A pre-submission entry denial saves no intent and records no `entry_attempt`, so it consumes no
  allowance.
- **`paper-check --submit` and `close` wait on the broker (2026-11-05 live run):** the check used to supervise forever after entry (hung 30 min, no output). It now passes `ProtectionWatch` as the supervisor's `until` and a 5-minute `deadline` (`runtime/paper_check.py`); it exits 0 when protected or unfilled-and-flat, FAILED on kill/timeout, and leaves the protected position at the broker. `close` used to read positions immediately, so a market sell filling ~1 s later reported "flatten pending"; `await_flat` now refreshes for up to 30 s with 429 backoff. `Executor.view` holds the latest refresh's positions and flattened orders so these waits cost no extra requests.

_Living doc — refresh with /project-docs when it drifts._
