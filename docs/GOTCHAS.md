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
  Use 15 bps per fill (10/20 sensitivity), recorded executable quotes and full operating
  expenses; broker paper equity alone is not net experiment performance.
- **IEX stream limit:** The plan records a 30-symbol Basic limit. Budget up to 25 owner
  stocks plus SPY and held names, checking the actual union. IEX is not consolidated SIP;
  label the feed, verify entitlement and never silently substitute delayed data.
- **devpc off at close:** Local jobs cannot flatten while the PC is down. Preserve broker
  protection and record a strategy breach; an independent always-on supervisor is required
  before promising outage-resistant closure. Stops cannot cap overnight gaps.
- **LLM look-ahead:** Historical news may be inside model training. Forward observation
  tests the hypothesis; replay stored outputs tests mechanics, not reproducible inference.
- **Partial-fill protection:** Bracket legs activate after full parent fill. Persist the
  five-second deadline; cancel, await terminal state and reconcile before protection/flatten.
  Restart logic does not remove an outage-time gap. Both bracket exits can fill in extremes.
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

_Living doc — refresh with /project-docs when it drifts._
