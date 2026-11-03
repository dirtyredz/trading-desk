# Decisions

Accepted design, pending implementation. Sources: [plan](plans/2026-11-02-build-plan.md)
and [review §7](research/2026-11-02-architecture-soundness.md#7-top-changes-ranked-by-impact).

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

_Living doc — refresh with /project-docs when it drifts._
