---
id: dk-d5e254ef
type: feature
created: 2026-11-02
status: todo
since: 2026-11-02
area: delivery
priority: P2
rank: z
parent:
fixes: []
blocked_by: [dk-3419dbd0, dk-89f9ba9c]
relates: []
---
# Implement Phase 4 — Controls, accounting, frozen epochs and forward paper activation

Source: docs/plans/2026-11-02-build-plan.md, section 3.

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
