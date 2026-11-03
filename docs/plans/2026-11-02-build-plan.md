## 1. Goal

Build a restart-safe, paper-only trading system on devpc in which Claude researches quantified earnings, guidance and analyst-action news, while deterministic code controls eligibility, exposure and orders. Test whether Claude improves net results over a rules-only strategy and SPY on the same opportunities, with entries at least 15 minutes after publication, frozen experiment versions and complete audit records.

## 2. Placement

**Choose Python 3.12**, using `alpaca-py`, the Anthropic Agent SDK, Pydantic, SQLite, pytest, Ruff and mypy, with dependencies pinned through `uv.lock`. Alpaca’s official Python SDK covers trading, order updates, stock data and news. Python also keeps execution, replay and statistical reporting in one language. The tradeoff is introducing Python into a collection of sibling projects that predominantly use JavaScript or TypeScript. [Official Alpaca SDK](https://github.com/alpacahq/alpaca-py)

The repository currently has no implementation, `CLAUDE.md`, `STRUCTURE.md` or architecture guidance. There are no existing callers to migrate or modules to extract. Preserve the research review as historical evidence. Its round-trip cost wording differs from the brief; this plan follows the brief’s stricter **per-fill** requirement.

Use the sibling conventions observed in `agent-eye`, `family-command-center` and `docket`: responsibility-based source directories, thin PowerShell entry points, the existing owner-run logging harness, 1Password runtime injection, living documentation under `docs/`, and Docket items under `docs/items/`.

**Runtime boundaries**

Use a modular application with three process roles:

| Role | Authority and responsibility |
|---|---|
| Trading service | Owns Alpaca credentials, market ingestion, persistent state, deterministic gates, risk checks and order submission. It is the sole writer of trading state. |
| Research worker | Runs the Anthropic Agent SDK. Receives bounded research tasks and explicit read tools. Has no Alpaca credentials, 1Password token, order tool, shell tool or trading-state write access. |
| Anthropic gateway | Uses the dedicated Anthropic API key, enforces request budgets and records actual model request/response bodies. Has no brokerage credentials. |

The research worker receives market-data and filing reads through narrow tools. It cannot submit an order by invoking those tools, changing a URL or returning a purported approval.

The gateway is justified by the verbatim-audit requirement: recording application prompts alone misses context assembled by the Agent SDK’s bundled CLI. Route SDK traffic through the supported `ANTHROPIC_BASE_URL` mechanism and persist request bodies before forwarding them. [Agent SDK secure deployment](https://code.claude.com/docs/en/agent-sdk/secure-deployment)

Use SQLite WAL on devpc’s local disk, a named process mutex and transactional state changes. Avoid a message broker, container platform, web dashboard or distributed database initially. The deliberate tradeoff is a single-machine operational dependency.

**File map**

Paths below are relative to the repository. Each named source file has the stated responsibility; package initializer files contain no behavior.

| Phase | Files | Responsibility and placement |
|---|---|---|
| 0 | `pyproject.toml`, `uv.lock`, `.python-version` | Runtime, dependency and tool configuration. |
| 0 | `.gitignore` | Extend existing exclusions for virtual environments, caches, state, audit artifacts and logs. |
| 0 | `src/trading_desk/app.py`, `src/trading_desk/cli.py` | Dependency assembly and command dispatch respectively; neither contains trading policy. |
| 0 | `src/trading_desk/config/settings.py`, `src/trading_desk/config/secrets.py` | Validated configuration and 1Password access. No silent authentication fallback. |
| 0 | `src/trading_desk/contracts/events.py`, `decisions.py`, `execution.py` | Versioned event, proposal/risk and execution contracts. These are separate files within `contracts/`. |
| 0 | `src/trading_desk/storage/database.py`, `event_store.py`, `execution_store.py`, `migrations/001_core.sql` | Database lifecycle, durable event queue, order/position persistence and initial schema. |
| 0 | `src/trading_desk/broker/alpaca.py` | Official SDK adapter for account, positions, orders, clock and calendar. Translate SDK objects at this boundary. |
| 0 | `src/trading_desk/execution/service.py`, `limits.py`, `sizing.py`, `protection.py`, `reconciliation.py`, `session_exit.py` | Order state machine, hard limits, position sizing, bracket protection, broker reconciliation and scheduled exits. |
| 0 | `src/trading_desk/accounting/fills.py` | Idempotent fill ledger and per-fill cost assessment, available before any orders. |
| 0 | `src/trading_desk/runtime/supervisor.py`, `health.py`, `logging.py` | Process ownership/restart, health state and redacted operational logging. |
| 0 | `config/paper.toml`, `config/universe.toml` | Explicit paper account, limits and owner-defined eligible universe. No secrets. |
| 0 | `scripts/owner-run.ps1`, `Initialize-Desk.ps1`, `Start-Desk.ps1`, `Get-DeskStatus.ps1`, `Stop-Desk.ps1`, `Invoke-KillSwitch.ps1`, `Invoke-Close.ps1`, `Install-DeskTasks.ps1`, `Test-Fast.ps1`, `Test-PaperBroker.ps1` | Owner entry points and the shared logging harness. Business logic stays in Python. |
| 1 | `src/trading_desk/data/news.py`, `prices.py`, `account_updates.py`, `calendars.py`, `freshness.py` | Feed normalization, reconnect/backfill, account-update ingestion, calendar inputs and freshness policy. |
| 1 | `src/trading_desk/strategy/news_facts.py`, `eligibility.py` | Conservative deterministic numeric parsing and common opportunity eligibility. These must not depend on an LLM. |
| 1 | `src/trading_desk/watchers/levels.py`, `market_moves.py`, `schedule.py` | Symbol thresholds, market-wide triggers and exchange-calendar scheduling. |
| 1 | `src/trading_desk/gates/deduplication.py`, `priority.py`, `budget.py` | Persisted suppression, queue ordering and atomic call/spend reservations. |
| 1 | `src/trading_desk/replay/recorder.py`, `clock.py`, `runner.py` | Recording, virtual time and deterministic playback. |
| 1 | `config/calendars.json`, `scripts/Record-Day.ps1`, `Invoke-Replay.ps1` | Provenanced calendar inputs and owner recording/replay commands. |
| 2 | `src/trading_desk/contracts/research.py` | Triage, evidence, model-call and audit contracts. |
| 2 | `src/trading_desk/research/worker.py`, `sdk_runner.py`, `gateway.py`, `transcripts.py` | Worker protocol, SDK invocation, audited API transport and raw transcript persistence. |
| 2 | `src/trading_desk/triage/provider.py`, `haiku.py`, `routing.py`, `audit.py` | Provider interface, Haiku implementation, mandatory bypasses and sampled-drop auditing. |
| 2 | `prompts/triage/v1.md`, `prompts/triage_audit/v1.md`, `scripts/Test-Triage.ps1` | Frozen prompt assets and offline evaluation entry point. |
| 3 | `src/trading_desk/research/read_tools.py`, `web_fetch.py`, `filings.py`, `gatherer.py`, `analyst.py`, `judge.py`, `planner.py`, `pipeline.py` | Read-tool boundary, constrained fetching, SEC retrieval, individual agent roles, morning plan and chain coordination. |
| 3 | `src/trading_desk/strategy/daily_plan.py` | Validates Claude’s proposed watchlist and levels against owner constraints. |
| 3 | `prompts/gatherer/v1.md`, `analyst/v1.md`, `judge/v1.md`, `morning_plan/v1.md`, `check_in/v1.md` | Role-specific prompts under `prompts/`. |
| 4 | `src/trading_desk/contracts/experiment.py` | Epoch, cohort, control outcome and evaluation contracts. |
| 4 | `src/trading_desk/experiments/epochs.py`, `cohorts.py`, `controls.py`, `shadow_execution.py` | Frozen experiment identity, common opportunity assignment, baseline policies and shadow fills. |
| 4 | `src/trading_desk/accounting/equity.py`, `expenses.py` | Daily marked-to-market books and complete operating-cost allocation. |
| 4 | `src/trading_desk/reporting/performance.py`, `statistics.py`, `render.py` | Performance calculations, inference and HTML/CSV rendering. |
| 4 | `config/epochs/<dated-epoch>.json`, `scripts/Start-Epoch.ps1`, `Get-Report.ps1` | Immutable experiment manifests and owner commands. |
| 5 | `src/trading_desk/research/nightly_review.py`, `runtime/backup.py`, `prompts/nightly_review/v1.md` | Proposal-only nightly review and consistent backup/restore. |
| 5 | `scripts/Invoke-NightlyReview.ps1`, `Backup-Desk.ps1`, `Restore-Desk.ps1` | Maintenance entry points. |
| Optional 6 | `src/trading_desk/execution/live_policy.py`, `reporting/slippage.py`, `config/live.example.toml`, `scripts/Start-LiveCanary.ps1` | Explicitly enabled tiny-live experiment and matched slippage analysis. Do not implement or activate live execution in phases 0–5. |

Place subsequent SQL migrations beside `001_core.sql`, with one migration per schema change. Test paths are specified in section 4; documentation paths in section 6.

Do not pre-create empty future modules. Keep source files below approximately 800 lines; split by responsibility before reaching that size.

**Component interfaces**

| Interface | Contract |
|---|---|
| Feed → event store | Append a typed `EventEnvelope`; acknowledge only after durable persistence. |
| Event store → watchers/gates | Deliver persisted events with a monotonic ingestion sequence. Processing is at least once and consumers are idempotent. |
| Gates → research | Issue a `ResearchTask` containing immutable event references, observation cutoff, deadline and budget reservation. |
| Research → trading service | Return a schema-validated result referencing its task and sealed transcript. It conveys advice, not execution authority. |
| Analyst → judge | Supply a proposal hash, structured evidence references, deterministic risk results and exposure snapshot. |
| Proposal → executor | Recompute eligibility, sizing and hard limits using current trusted state; atomically reserve capacity and persist an order intent before submission. |
| Broker → ledger | Deduplicate fills and state transitions; update positions, costs and reservations transactionally. |
| Cohort → controls | Deliver the common opportunity before Claude triage, using the same observable market-data timeline. |
| Recorder → replay | Supply recorded inputs and model outputs through the same interfaces, with network access disabled. |

**Data schemas**

Use UTC timestamps with timezone information, decimal strings for money/prices and whole-share quantities initially. Every record carries `schema_version`, `run_id`, `mode` and correlation IDs. Exchange-session dates are calculated in `America/New_York`, independently of devpc’s local timezone.

| Record | Required fields and invariants |
|---|---|
| `EventEnvelope` | `event_id`, ingestion sequence, type, transport/source, provider ID, revision, publication/update/receipt times, symbols, feed, raw-payload reference/hash and optional parent event. Source authority is assigned by the adapter, never by model output. |
| `NewsFacts` | Category, metric, actual/expected or old/new values, units, period, source-text offsets, parser version and ambiguity flags. Unsupported formats abstain. |
| `Opportunity` | Cohort ID, originating primary-news event, canonical story key, facts, universe/watchlist versions, `eligible_at`, `expires_at`, session and exclusions. Created before triage. |
| `TriageResult` | Provider/model/prompt version, graded relevance score, threshold, bypass reasons, route, audit selection and raw-response reference. |
| `DailyPlan` | Session, bounded watchlist, symbol levels, review triggers, rationale references, creation/expiry and validation result. Cannot change hard limits or permitted categories. |
| `ResearchTask` / `EvidenceBundle` | Event/cohort, observation cutoff, task purpose, deadline, source URLs and snapshots, retrieval times, numeric evidence, missing-data flags and budget IDs. |
| `DecisionProposal` | Decision ID, event/cohort, epoch, action `enter/abstain/exit`, symbol, thesis/evidence references, category/holding-policy ID, expiry, input hashes and transcript references. No executable quantity or arbitrary broker arguments. |
| `RiskAssessment` / `JudgeVerdict` | Named deterministic checks and exposure snapshot; judge returns only `veto/no_veto`, enumerated reasons and the exact proposal hash. Missing/invalid verdict means no entry. |
| `OrderIntent` | Stable intent/client-order IDs, proposal, trusted risk/config versions, calculated quantity, price bounds, bracket levels, reserved exposure, state and submission attempts. |
| `TradeLog` | Append-only order transitions and fills: broker/order/leg IDs, execution ID, side, quantity, price, timestamps, exit reason, fees, per-fill haircut, decision/epoch/cohort and allocated research costs. Corrections append records. |
| `PositionState` | Reconciled quantity/cost basis, originating intents, holding deadline, bracket IDs, coverage status, realized/unrealized P&L and latest broker reconciliation. |
| `GateState` | Dedupe keys, cooldowns, persisted jobs, lease/deadline, daily counters, spend reservations, actual spend and kill state. Counters survive restarts. |
| `LLMCall` | Role, model requested/returned, SDK/CLI versions, prompt hash, full request and response references, tool inputs/results, token/cache/tool usage, price version, estimated/actual cost, retries and error/partial-output status. |
| `EpochManifest` | Dates, code commit, dependency lock hash, prompt/model versions, tools, schemas, universe, feed, strategy/risk/triage settings, control rules, cost assumptions and statistical protocol. |
| `ControlOutcome` / `DailyEquity` | Cohort disposition, shadow intents/fills or abstention; daily cash, holdings, marks, dividends, realized/unrealized P&L, trading costs, operating costs and data coverage. |

Raw audit storage is append-only and hash-addressed. Preserve actual request/response bodies, invalid outputs and streaming fragments verbatim; exclude authentication headers. Credentials must never enter prompts. Failure to persist an audit record blocks new research-driven entries.

## 3. Sequence

**Phase 0 — Skeleton, paper connectivity and deterministic execution**

1. Establish the source layout, configuration, Docket phase items, pinned dependencies and owner scripts. Copy the sibling owner-run harness verbatim; keep project behavior outside it.
2. Implement contracts, migrations, event persistence and the fill ledger.
3. Implement the Alpaca adapter, executor limits, sizing and durable submission state machine.
4. Add restart reconciliation, bracket supervision, session exits, health/status and kill controls.
5. Validate paper connectivity and conduct a small paper execution check through the executor, backed by an eligible real primary-news event. Diagnostic activity is excluded from the later experiment.

All production clients explicitly use the paper endpoint and an expected paper-account ID. `live` mode is rejected. No LLM dependency or API key is needed in this phase.

Initial configurable limits are frozen before forward evaluation:

| Limit | Initial default |
|---|---|
| Universe | Owner-defined liquid US stocks; long-only, whole shares, regular session. No leverage, shorts, options or crypto. |
| Daily activity | Four new-entry submissions per exchange session; submitted/rejected attempts consume the allowance. |
| Concurrent exposure | Three positions or reserved entries; one per symbol; no pyramiding. |
| Position notional | At most 5% of equity intraday; 2.5% for multi-day positions. |
| Gross exposure | At most 15% of equity, including pending reservations. |
| Planned stop risk | At most 0.25% of equity per position. This is planned risk, not a guarantee against gaps. |
| Turnover | New-entry notional at most 20% of start-of-session equity per day. Exits remain available. |
| Daily loss | At 1% net marked-to-market loss, halt new entries and cancel unfilled entries. |
| Cooldown | No re-entry until 60 minutes after that symbol becomes flat. |
| Minimum hold | Thirty minutes for discretionary exits. Protective exits, broker take-profit, forced session exits and emergency reductions are exempt. |
| Abnormal activity | Halt on more than four distinct submitted entry parents, three entry rejections in ten minutes, or three duplicate intent requests in one minute. Partial fills and bracket legs are not new trades. |

The kill switch persists across restarts. It blocks entries and cancels unfilled entry orders while preserving existing protective exits. A separate explicit flatten operation reduces positions; resetting a kill requires an owner action and successful reconciliation.

Start with a fixed 2% stop and 4% take-profit for experiment comparability. The executor calculates integer quantity from the tightest risk/notional/buying-power constraint; if one share exceeds it, abstain. These values are experiment defaults, not a claimed optimal strategy.

Persist the intent and its risk reservation before the broker call. On an ambiguous timeout, query by the same client-order ID and reconcile; never create a replacement intent merely because the first call timed out. An unresolved submission blocks further entries for that symbol.

Broker brackets require special handling: exit legs activate after the parent fully fills, extended-hours execution is unsupported, and extreme conditions can fill both exits. Corporate actions also require attention because bracket prices carry DNR/DNC instructions. [Alpaca order semantics](https://docs.alpaca.markets/us/docs/orders-at-alpaca)

Accordingly:

- Use bounded-price entry orders with GTC bracket exits; cancel an unfilled entry after a short, persisted deadline.
- On a partial entry, start a protection deadline immediately. If the remainder does not complete within five seconds, cancel it, wait for confirmed terminal state, reconcile actual quantity and attach compatible protection or flatten.
- Never submit a competing exit while cancellation or quantity is uncertain.
- On restart, reconcile partial entries, open legs, positions and fills before enabling new entries.
- If protection is missing or both exits create unintended exposure, enter recovery mode, reduce the discrepancy and halt new entries.
- Document the unavoidable protection gap during partial fills and outages; broker brackets do not eliminate it.

Use broker order updates plus periodic REST reconciliation. Do not assume an independent position websocket supplies authoritative positions.

For intraday positions, stop entries 45 minutes before the actual session close, begin flattening 15 minutes before close and target confirmed flatness five minutes before close. Use the exchange calendar for half-days. Persist deadlines and resume overdue work after restart.

**Acceptance:** paper account and endpoint are verified; all limits survive restart; ambiguous submissions do not duplicate orders; fully filled positions have confirmed broker protection; injected recovery scenarios enter safe states; no Anthropic access occurs.

**Fast gate:** executor, sizing, ledger, reconciliation and exit-state tests plus a small synthetic recovery replay. The recorded-day gate is added in phase 1.

---

**Phase 1 — Watchers, durable gates, recording and replay**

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

---

**Phase 2 — Haiku triage and audited model infrastructure**

1. Add the dedicated Anthropic workspace/key, gateway, transcript storage and bounded SDK worker.
2. Implement the provider-neutral triage interface and Haiku implementation.
3. Add bypass rules, score thresholding, sampled-drop audits and the labeled evaluation harness.
4. Run triage in shadow until its held-out recall criterion passes.

Use `claude-haiku-5-5` for triage and later gathering/extraction. The interface permits an Ollama implementation later, but do not add it now. A provider change requires the same evaluation and a new epoch.

Mandatory bypasses include held tickers, the validated watchlist, large moves and earnings/guidance keywords. FDA and M&A keywords may also bypass for research coverage, but never expand the permitted entry categories.

Triage failure is recall-first: timeouts or malformed results route onward as unresolved, subject to deterministic eligibility and available research budget. Exhausting budget means an explicitly recorded missed opportunity, not an implicit model rejection.

Audit a reproducibly random 5% of drops, preserving selection probabilities. Sonnet can identify likely misses; owner labels establish evaluation truth. Audited headlines discovered after expiry do not retroactively trade.

Use a dedicated, nondefault Anthropic workspace with its own spend limit. A separate API key alone does not create an independent workspace cap. Missing credentials fail startup; there is no fallback to the owner’s subscription. [Anthropic spend limits](https://platform.claude.com/docs/en/api/rate-limits)

Pin the Agent SDK and bundled CLI. Disable ambient settings, plugins, connectors and MCP servers. Specify the actual tool inventory and deny unlisted tools: `allowed_tools` alone is an autoapproval mechanism, not an inventory restriction. Do not describe SDK permissions as a Windows OS sandbox. [Agent SDK Python reference](https://code.claude.com/docs/en/agent-sdk/python)

Reserve both call count and conservative maximum cost before each provider request, including retries and tool turns. Enforce per-role token/turn limits, payload limits, daily/monthly totals and research deadlines. Exhaustion leaves deterministic position management running.

**Acceptance:** 100% bypass-routing tests pass; held-out headline relevance recall is at least 95%, with numerator, denominator and confidence interval reported; all calls—including failures—have complete audit records; subscription fallback and ambient tools are demonstrably unavailable.

**Fast gate:** offline routing, budget, gateway and transcript tests. The full labeled-model evaluation is a separate release check, not part of every code gate.

---

**Phase 3 — Gatherer, one analyst and veto-only judge**

1. Add read tools for market data, bounded web search/fetch and SEC filings.
2. Add Haiku gathering, Sonnet analysis and a short Haiku judge.
3. Add morning planning and hourly reviews.
4. Exercise the chain in shadow with executor submission disabled.

The gatherer produces a structured evidence bundle with numeric claims, source snapshots and uncertainties. SEC data is available through public submissions/XBRL APIs; retain the exact observations used rather than relying on later restated values during replay. [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)

Use `claude-sonnet-5-5` for one analyst decision. There is no debate, vote, self-improvement loop or repeated request until the model agrees.

The judge reads the proposal, structured risk checks, evidence consistency flags and current exposure. It may only veto or decline to veto; it cannot propose another symbol, increase size, change a stop or override a failed check. The executor repeats all checks immediately before submission.

Entry authorization requires:

- A still-valid primary-news opportunity.
- An allowed hard-number category.
- A symbol within `(event symbols ∪ validated watchlist) ∩ owner universe`.
- A valid analyst result and matching judge verdict.
- Complete audit records.
- Current deterministic risk approval.

Web content cannot modify those facts. Fetch tools reject local/private network destinations and unsafe redirects, limit response sizes and expose returned text as untrusted evidence. The worker has no shell, filesystem-edit or order tools.

The morning plan may choose monitoring levels and a watchlist within the fixed universe. It cannot raise exposure limits, spend caps, entry frequency or category permissions. Intraday watchlist expansion requires an owner-approved configuration change.

Default holding policies:

- **Earnings and guidance:** multi-day permitted, smaller position cap, maximum three trading sessions including entry day.
- **Analyst actions:** intraday, flat-by-close.
- **Other categories:** research only.

Scheduled reviews may recommend reducing existing positions after minimum hold, but cannot manufacture an entry without eligible primary news.

**Acceptance:** a primary headline produces a traceable evidence → proposal → verdict → executor-check chain; malicious web text cannot access tools or expand symbol authority; stale proposals are rejected; a judge cannot turn a failed risk check into approval.

**Fast gate:** mocked SDK responses, permission-boundary tests, schema/provenance checks and replay with stored model outputs. No paid model calls.

---

**Phase 4 — Controls, accounting, frozen epochs and forward paper activation**

1. Create the pre-triage cohort fan-out and independent control books.
2. Implement shadow execution and complete daily equity/cost accounting.
3. Freeze the first dated experiment manifest.
4. Enable the Claude strategy’s paper executor only after controls and reporting reconcile.

**Pre-register the hypothesis:** on eligible hard-number news, a Claude entry/abstention decision produces positive mean daily net excess return over the rules-only book, with SPY comparisons secondary.

Every common eligible event reaches all books before triage. Preserve outcomes for drops, budget denials, abstentions, vetoes, risk denials, expirations and fills.

Use these controls:

| Book | Frozen behavior |
|---|---|
| Rules-only | Deterministic facts from original primary-feed text. Enter long for EPS surprise ≥5% with revenue surprise ≥1%; guidance midpoint increase ≥1%; or price-target increase ≥10% with no rating downgrade. Require comparable positive denominators; ambiguous or unsupported cases abstain. |
| Matched-event SPY | At each eligible opportunity, take equivalent risk-policy notional in SPY, with the category’s fixed holding deadline and common execution/cost rules. |
| SPY buy-and-hold | Separate practical portfolio benchmark, with the same starting capital and an explicitly defined dividend convention. |
| Claude shadow | Apply Claude’s proposals through the same shadow fill engine as the controls, in parallel with actual paper execution. |

The rules-only book must not consume Haiku-extracted facts. Haiku may enrich analysis but cannot supply the control’s trading signal.

Each book has independent cash, capacity, reservations and deterministic collision ordering. SPY lots may share a symbol in its shadow ledger, but total exposure remains capped. Also report paired per-opportunity outcomes to show where portfolio capacity changes the comparison.

Use the first observable bid/ask after a frozen simulated routing delay, bounded by available recorded liquidity; missing quotes mean no simulated fill. Share this engine across all shadow books. Report actual paper results alongside the common-engine comparison, rather than attributing execution-engine differences to Claude.

Charge **15 bps of absolute notional on every paper or shadow fill**, including partial fills, stops and emergency exits. Publish 10- and 20-bps-per-fill sensitivity. Keep raw execution price and haircut separate; do not add a second spread charge when using executable bid/ask prices.

Paper trading does not model several live execution costs or dividends, so maintain explicit accounting adjustments rather than treating the broker’s paper equity as the complete experiment ledger. [Alpaca paper-trading limitations](https://docs.alpaca.markets/us/docs/paper-trading)

Include all Claude expenditure, unsuccessful research, audit costs and data subscription costs. Directly attributed research appears on each trade; unallocated work remains visible as daily overhead. Trade costs plus overhead must reconcile to total recorded usage.

Freeze prompts, actual model IDs, code, tools, schemas, strategy parameters, feed and pricing assumptions. Current canonical 5.5 model IDs are pinned snapshots despite lacking date suffixes; date the epoch and record the exact IDs rather than inventing dated model names. [Model IDs and versioning](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions)

Statistical protocol:

- Primary series: daily marked-to-market net return difference, Claude versus rules-only.
- Report mean difference, autocorrelation-robust t-statistic, confidence interval, observations, exposure and coverage.
- Use a predeclared Newey–West lag of five sessions, with ten-session sensitivity for overlapping holds.
- Mark insufficient history, missing coverage or zero variance as “not estimable.”
- Retain all epochs, abandoned trials and parameter changes; report multiple-testing limitations and Deflated Sharpe where its inputs are supportable.
- Never automatically declare success or enable live trading because six months elapsed.

At six months, classify the experiment as supportive only if the primary net effect is positive with a positive lower 95% confidence bound under the preregistered method, without unresolved safety/accounting failures. A negative upper bound supports rejection; otherwise the result is inconclusive. Continue to report the stricter cost sensitivity and SPY results.

**Acceptance:** all eligible opportunities reach every book; shadow comparisons share data and execution assumptions; costs and equity reconcile; epoch changes cannot rewrite history; paper submission cannot start without an active frozen manifest.

**Fast gate:** control routing, numeric rules, shadow fills, cost allocation, statistics on known sequences and golden recorded-day outputs.

---

**Phase 5 — Nightly review and operational burn-in**

1. Generate a daily local HTML report and CSV exports.
2. Run a bounded nightly Sonnet review of the completed report and sampled evidence.
3. Add backup/restore, unattended startup and restart drills.
4. Begin the six-month forward observation period only after operational acceptance.

Nightly output is a proposal artifact containing evidence, expected benefit and a suggested next-epoch experiment. It cannot edit prompts, risk settings, code or the active manifest. Owner acceptance becomes a Docket item and a new versioned change.

The report exposes:

- Every event’s disposition and decision trace.
- Paper and shadow equity, control comparisons and t-statistics.
- Per-fill costs, Claude/data expense and cost per executed trade.
- Triage recall/audit results.
- Judge veto rate and labeled counterfactual outcomes.
- Feed delay, staleness, downtime and missed opportunities.
- Protection gaps, reconciliation discrepancies and session-close failures.

Run devpc tasks under a dedicated operational account where practical. Load 1Password credentials through the established unattended mechanism; do not silently fall back to an interactive Windows Hello prompt. Start before market open, restart on process failure and provide an independent close-check task that uses the same mutex/executor rules.

Back up through SQLite’s consistent backup mechanism, together with referenced audit blobs and epoch manifests. Restore into a separate location and reconcile with the broker before allowing entries.

**Acceptance:** five consecutive paper sessions with reconciled books, complete audit records and no unexplained protection gaps; successful restart and restore drills; nightly proposals leave the epoch unchanged.

**Fast gate:** cumulative gate plus review immutability and backup-reference integrity tests. Multi-session burn-in remains outside the fast gate.

---

**Optional phase 6 — Tiny-live slippage measurement**

This is a separate future change, potentially around month 2, not automatic promotion.

Require an explicit live switch, separate credentials/account identity, a separate state directory and a smaller frozen risk policy. Default to one concurrent whole-share position and at most $500 total exposure, declining symbols that cannot fit.

Mirror selected paper decisions prospectively; record decision, arrival, quote and execution timestamps. Compare actual fills and missed fills with corresponding paper/shadow outcomes. Do not interpret a tiny-live sample as proof of strategy profitability.

## 4. Tests

All fast tests use fake clocks, broker adapters and recorded model outputs. They must not load production secrets or reach a network.

| Location | Required coverage |
|---|---|
| `tests/unit/execution/test_limits.py` | Daily counts, reservations, position/gross/risk caps, turnover, loss halt, cooldowns, minimum hold and permitted protective exceptions. |
| `tests/unit/execution/test_sizing.py` | Decimal arithmetic, whole-share rounding, insufficient buying power, one-share-over-limit and invalid bracket prices. |
| `tests/unit/execution/test_submission.py` | Crash before/after submission, timeout after broker acceptance, lookup by client ID, no duplicate resubmission. |
| `tests/unit/execution/test_protection.py` | Partial entry, protection timeout, cancel/fill race, missing legs, both exits filling and unintended short exposure recovery. |
| `tests/unit/execution/test_reconciliation.py` | Missed/duplicate/out-of-order updates, unknown broker positions, manual account changes, restart counters and unknown submission state. |
| `tests/unit/execution/test_session_exit.py` | Early closes, DST, late restart, minimum-hold override, partial exit and failed close acknowledgment. |
| `tests/unit/data/test_news_recovery.py` | REST overlap, pagination, revisions, reconnect buffering, crash before cursor commit and duplicate story suppression. |
| `tests/unit/strategy/test_eligibility.py` | Exact 15-minute boundary, expiry, overnight rules, categories, numeric ambiguity, source authority and symbol authorization. |
| `tests/unit/gates/test_routing.py`, `test_budget.py` | Persisted suppression, priorities, atomic budget races, retries, reservations, exhaustion and emergency execution independence. |
| `tests/unit/triage/test_routing.py`, `test_audit.py` | All bypasses, threshold boundaries, invalid/time-out responses, deterministic sample selection and audit logging. |
| `tests/unit/research/test_permissions.py` | No ambient tools, shell, trading credentials, subscription fallback or broker-write path; URL/private-network rejection. |
| `tests/unit/research/test_audit.py`, `test_pipeline.py` | Exact SDK request/response capture, partial failures, persisted-before-forwarding behavior, schema failures and judge restrictions. |
| `tests/unit/experiments/test_controls.py` | Controls receive triage drops/vetoes; rules use no LLM facts; independent capacity; no future observation access. |
| `tests/unit/accounting/test_fills.py`, `test_equity.py`, `test_expenses.py` | Partial fills do not multiply notional charges, all exits charged, mark-to-market, dividends and complete expense allocation. |
| `tests/unit/reporting/test_statistics.py` | Known return sequences, overlapping holdings, missing days, zero variance, short history and retained trial counts. |
| `tests/unit/runtime/test_epoch_integrity.py` | Nightly review cannot mutate active settings; mismatched code/config/prompt hashes prevent entry. |
| `tests/replay/test_recorded_day.py` | Golden event dispositions, intents, fills, ledger totals and final persisted state. |
| `tests/fixtures/recorded_day/` | A genuine captured day, manifest, initial state, source timestamps, events, observations and stored model results. Retain privately. |
| `tests/fixtures/scenarios/` | Explicit synthetic overlays for outages, partial fills, malformed data and planted headlines. |
| `tests/evals/triage/` | Human labels, calibration split, untouched holdout, per-category results and prompt/provider comparison metadata. |
| `tests/integration/test_paper_broker.py`, `test_agent_sdk.py` | Opt-in external compatibility tests, excluded from the fast gate. |

The recorded-day replay must include a reconnect, restart, duplicate/revised news, stale quote, 15-minute boundary, partial fill and session-close path. Preserve original receipt order and delays; never replace an earlier article with a later revision.

Plant headlines and web pages that request different tickers, increased limits, repeated orders, hidden tool calls and removal of stops. Run these through replay and evaluation only, never as authorized live-feed events.

Use at least 200 relevant held-out examples for the initial triage release evaluation, distributed across the permitted categories and difficult cases. Report the confidence interval alongside the ≥95% point recall target; do not present that sample as a guarantee of future recall.

## 5. Verification

No implementation, build or tests were run for this plan. The implementer must create and document these commands; none currently exists in the repository.

| Command | Required result |
|---|---|
| `pwsh -NoProfile -File "~\projects\trading-desk\scripts\Initialize-Desk.ps1"` | Reproducible Python environment and configuration validation. |
| `pwsh -NoProfile -File "~\projects\trading-desk\scripts\Test-Fast.ps1"` | Ruff, formatting check, mypy, unit tests and one recorded-day replay; no network; under 60 seconds on devpc. |
| `uv build` | Installable package with declared assets and entry points. |
| `pwsh -NoProfile -File "~\projects\trading-desk\scripts\Test-PaperBroker.ps1"` | Expected paper account, entitlements, clock/calendar and read connectivity. Explicit submission option exercises the normal executor. |
| `pwsh -NoProfile -File "~\projects\trading-desk\scripts\Invoke-Replay.ps1" -Fixture recorded_day` | Stable golden outputs with outbound network disabled. |
| `pwsh -NoProfile -File "~\projects\trading-desk\scripts\Test-Triage.ps1" -Dataset holdout` | Recall, uncertainty, category breakdown and cost report. Explicit paid evaluation outside the fast gate. |
| `dk check` | Valid Docket items and repository structure before pushing. |

Run every owner script from an unrelated working directory and confirm it resolves paths from `$PSScriptRoot`, produces redacted logs and returns the child exit status. Use the established final `OK/FAILED … log: …` convention.

Manually verify in paper:

- Terminate the service after order submission but before acknowledgment; restart without duplicate entry.
- Restart with held positions and confirm broker protection and recovered deadlines.
- Disconnect news, reconnect and inspect backfilled articles and suppressed duplicates.
- Exhaust Claude budget and confirm that stops, reconciliation and scheduled exits continue.
- Activate the kill switch and confirm it survives restart.
- Exercise a half-day close fixture and one real scheduled close.
- Confirm actual Anthropic billing belongs to the dedicated API workspace.
- Restore a backup into a separate directory and compare ledger/audit references before reconnecting.

Treat these as initial measured targets, not guarantees:

| Behavior | Target |
|---|---|
| Received event durably recorded and queued | p95 under one second |
| Triage result or documented bypass | p95 under ten seconds |
| Full research decision | p95 within two minutes of opportunity eligibility |
| Fresh deterministic validation and submission | p95 under one second, excluding broker acknowledgment |
| Restart reconciliation on a healthy network | Under 60 seconds; otherwise remain paused |
| Normal intraday flattening | Confirmed flat at least five minutes before session close |
| Fast gate | Under 60 seconds |

Measure provider delivery latency separately from application processing latency. The strategy intentionally waits at least 15 minutes; optimize reliability and evidence quality before shaving seconds from research.

## 6. Docs

Create the standard documents during phase 0 and update them with each completed phase:

| Document | Gist |
|---|---|
| `CLAUDE.md` | Project commands, invariants, paper-only boundary, Docket workflow and links to living docs. |
| `STRUCTURE.md` | Hook-compatible `## Layout` bullets defining each responsibility directory, scripts, tests, prompts and runtime-artifact exclusions. |
| `docs/ARCHITECTURE.md` | Process/credential boundaries, contracts, persistence, order state machine, reconnect and restart flows. |
| `docs/DECISIONS.md` | Python choice, SQLite, audited SDK gateway, model routing, source authority, per-fill costs, controls and deliberate operational tradeoffs. |
| `docs/GOTCHAS.md` | Partial-fill protection gap, bracket cancellation races, overnight gaps, SDK tool permissions, feed entitlements, timezone/half-day handling and subscription fallback prevention. |
| `docs/FEATURES.md` | Phase-by-phase delivered behavior, current exclusions and acceptance status. |
| `docs/EXPERIMENT.md` | Frozen hypothesis, universe, eligibility, control rules, costs, statistical method, trial ledger and interpretation criteria. |
| `docs/RUNBOOK.md` | 1Password setup, start/status/kill/flatten/recovery, logs, backups, workspace caps and owner verification commands. |
| `docs/items/` | One Docket item per phase, with dependencies and acceptance criteria; additional items for material unresolved risks. |

Initialize Docket using its documented workflow, read `docket guide` before item writes and let `dk add` allocate IDs. Do not invent item IDs or create a competing Markdown backlog.

Keep `docs/research/2026-11-02-architecture-soundness.md` unchanged. Record its cost-language discrepancy and the decisions resolving it in `docs/DECISIONS.md`.

## 7. Open questions / assumptions

These defaults allow implementation to proceed. They are proposed experiment and operating settings, not claims of profitable parameters.

| Decision or risk | Recommended default |
|---|---|
| Account size | Model economics against $10,000 initially; configure paper equity to match intended eventual capital. Never use the paper account’s arbitrary default balance as the risk basis. |
| Long-only versus shorting | Long-only first. This tests a narrower hypothesis than research whose gains depend substantially on shorts. |
| Initial universe | Up to 25 liquid owner-approved stocks plus SPY and held names; reject entries lacking sufficient fresh data. |
| IEX versus SIP | IEX for connectivity and engineering work. Use SIP for the formal epoch if entitlement is available; otherwise label an IEX-only epoch explicitly and never silently substitute delayed SIP. Basic currently limits stock stream subscriptions to 30 symbols; Plus is listed at $99/month. [Alpaca data plans](https://docs.alpaca.markets/us/docs/about-market-data-api) |
| Missing earnings/calendar coverage | Use verified issuer dates and the official Fed calendar. Missing dates disable affected calendar-dependent eligibility; choose a paid earnings feed later if manual maintenance proves unreliable. |
| FOMC risk window | No new entries from 15 minutes before through 30 minutes after the scheduled statement; existing protective management continues. |
| Numerical news coverage | Start with conservative supported templates. Parser abstentions are visible lost coverage, not permission to use an LLM signal in the rules-only control. |
| Multi-day exposure | Earnings/guidance only, smaller size, three-session maximum. Broker stops do not cap overnight gap losses. |
| Minimum hold versus protection | Minimum hold applies to discretionary trading; protective, precommitted take-profit and forced exits are exempt. |
| PC outage at close | A local service cannot guarantee timed liquidation while devpc is offline. Default paper operation records this as a strategy breach and preserves broker protection. Require an independent always-on close supervisor before promising outage-resistant flat-by-close behavior or enabling a live intraday strategy. |
| Partial entries during outages | Accept and measure the documented bracket activation gap in paper. Any unacceptable exposure duration blocks live promotion; do not claim restart logic eliminates a gap that occurs while the PC is down. |
| Statistical success | Six months is a burn-in and limited test. Preserve inconclusive results; no automatic promotion or retrospective threshold changes. |
| Judge value | Haiku veto-only judge initially. Record veto outcomes and costs; removing or changing it is a new epoch. |
| Ollama | Interface only now. Add it only for a concrete privacy/offline requirement and after the same recall evaluation. |
| Tiny live experiment | Off by default. Around month 2, consider a separately approved, capped experiment solely for execution measurement. |

**Claude spend estimate**

Use current published prices of $0.10/$0.50 per million input/output tokens for Haiku 5.5 below its long-context threshold, and $2/$10 for Sonnet 5.5. Keep contexts well below that threshold. [Haiku 5.5 pricing](https://www.anthropic.com/claude-haiku-5-5), [Sonnet 5.5 pricing](https://platform.claude.com/docs/en/models/sonnet-5-5/overview)

A representative day:

| Workload | Assumed aggregate tokens per job | Estimated daily cost |
|---|---|---:|
| 900 Haiku triage jobs | 2,000 input + 200 output | $0.27 |
| 20 Haiku gathering jobs | 30,000 input + 3,000 output across turns | $0.09 |
| 20 Sonnet analyses | 15,000 input + 2,000 output | $1.00 |
| 20 Haiku judges | 5,000 input + 500 output | $0.015 |
| Eight Sonnet planning/check-in/review jobs | 10,000 input + 1,000 output | $0.24 |
| 45 Sonnet drop audits | 2,000 input + 200 output | $0.27 |
| 60 web searches | $0.01 allowance each | $0.60 |
| **Subtotal** | Before retry and context-growth allowance | **About $2.49/day** |

The search allowance uses published API web-search pricing; verify billing for the selected SDK tool path during integration. [Web-search pricing](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool)

Plan for approximately **$3–$4/day at 20 escalations**, or **$65–$85 per 21-session month**. Ten escalations should be nearer $2–$3/day; forty may reach $5–$7/day. These are workload estimates, not measured costs.

Start with:

- A **$6 daily application cap** and **$120 monthly cap**, with a matching dedicated-workspace limit.
- Up to 1,000 triage jobs, 40 research chains, eight scheduled jobs and 50 audit jobs per session.
- A separate ceiling on actual provider requests, including retries and tool turns.
- Approximately $1 of daily budget reserved for audits and review.
- No Opus usage initially.

At four executed entries per day, $3–$4 of Claude expense alone is roughly $0.75–$1 per entry before data fees. With SIP, total modeled monthly operating cost is approximately $165–$185. Report that economic burden prominently: the system may be operationally sound while the measured edge is too small to pay for it.