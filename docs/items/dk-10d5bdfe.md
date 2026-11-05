---
id: dk-10d5bdfe
type: feature
created: 2026-11-02
status: done
since: 2026-11-05
area: delivery
priority: P2
rank: n
parent:
fixes: []
blocked_by: [dk-4ca4c631]
relates: []
---
# Implement Phase 0 — Skeleton, paper connectivity and deterministic execution

Source: docs/plans/2026-11-02-build-plan.md, section 3.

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

## Evidence record (2026-11-05)

- **Build:** local main 60752e6 (fixes 96c6345, a94fab9, 83a7c28, dcc93ba, fb9c2e8, 60752e6). Paper account (redacted).
- **Symptoms before:** 2026-11-04 AMGN: a held bracket stop was misread as missing, so the legs were cancelled and the desk crashed. AMD: on a partial fill the 5 s deadline stripped the legs, and polling hit HTTP 429. 2026-11-05 09:30 UBER: the fills came in pieces and protection held, but paper-check never exited (supervisor loop) and close reported FAILED before its sell filled.
- **After (live paper, 2026-11-05 10:50 CST):** Test-PaperBroker -Submit V, news 62931896 (Truist Buy, PT $470, analyst). Filled. The desk reported protected and exited OK (exit 0) in 15 s. Independent broker read: take-profit NEW, stop HELD. Invoke-Close then returned OK (exit 0); the market sell filled. Account flat, 0 open orders, equity (redacted). A same-symbol re-entry (UBER) was correctly denied by cooldown.
- **Integrated check:** passed live on paper. Fast gate on main: ruff, mypy, 156 pytest pass.
- **Not proven live:** the replacement OCO after a partial fill that misses the 5 s deadline (fb9c2e8). The UBER partial fills completed within 4 s, so that path is covered by unit tests only.
- **Evidence (ignored):** .tmp/uber-20261105/, .tmp/visa-20261105/ (DB snapshot + run logs), .tmp/incident-amgn-20261104/, .tmp/incident-amd-20261104/.
- **Post-refactor re-check (2026-11-05 13:50 CST, main a6c62c2, after the structure refactor):** Test-PaperBroker -Submit SO, news 62913904 (Southern raises FY2026 adj EPS guidance to $4.70 vs $4.59 est, guidance). Filled; the desk reported protected and exited OK in 16 s. Broker read: take-profit NEW, stop HELD. Invoke-Close returned OK. Account flat, 0 open orders, equity (redacted). Evidence: .tmp/so-20261105/.
