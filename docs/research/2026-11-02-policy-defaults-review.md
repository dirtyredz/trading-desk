# Policy defaults review: the 15 owner defaults and the Phase 0 limits

Research only, 2026-11-02. Nothing else in the repo was changed. Input: build plan section 7 and the Phase 0 limits table (`docs/plans/2026-11-02-build-plan.md`), the architecture review (`docs/research/2026-11-02-architecture-soundness.md`), and the 15 "Confirm owner policy" Docket items. Each item's text is identical to its plan row.

Evidence is tagged. External pages were fetched on 2026-11-02 and treated as untrusted data. "Calc" means my own arithmetic, with the assumptions stated. "Unverified" means I could not confirm it from a primary source.

## Verdict tally

| Verdict | Count | Items |
|---|---|---|
| KEEP | 8 | Long-only, numerical news coverage, multi-day exposure, minimum hold, PC outage at close, partial entries during outages, judge value, Ollama |
| CHANGE | 5 | Initial universe, IEX versus SIP, missing earnings/calendar coverage, FOMC window, statistical success |
| OWNER CALL | 2 | Account size, tiny live experiment |

Phase 0 limits: keep the structure and change three things (per-fill cost haircut, stop calibration timing, SPY and high-priced stocks under whole-share sizing). See section 3.

## Top changes, ranked by impact

1. **Widen the universe (25 names to about 100-150) and stop treating "4 trades/day" as the sample-size lever.** With 25 stocks, hard-number events are probably around 400-600 in six months, heavily clustered around earnings dates, and many of them are not tradable. The universe, not the daily cap, sets the sample. Even at 500 trades the experiment can only detect about 31 bps/trade of edge versus zero (calc). It cannot detect a Claude-minus-rules difference of 10-15 bps. Section 2.
2. **Rewrite the statistical-success rule around what is detectable.** Pre-register the minimum detectable effect and a "not estimable or underpowered" outcome. Make a clustered, event-level paired comparison co-primary with the daily Newey-West series. Treat "inconclusive" as the expected result, not a failure. Section 1, row 12.
3. **Be explicit that $10k cannot pay for Claude, and decide how to report it.** API cost alone is 7.8-10.2% of $10k per year. With SIP it is about 20-22%. Report a pre-API-cost skill test as primary, and publish break-even equity as a secondary result. Section 2.
4. **Do not buy SIP ($99/mo) for the formal epoch.** Run on real-time IEX plus free historical SIP older than 15 minutes for after-the-fact marking, and label the epoch IEX. SIP is a bigger drag on a $10k account than the data-quality gain is worth until an edge shows up. Section 1, row 4.
5. **Lower the primary cost haircut from 15 to about 5 bps per fill, with 10/15/20 as sensitivities.** 15 bps per fill is 30 bps round trip. The only published edge (Lopez-Lira & Tang) is unprofitable at 20 bps round trip, so the control books are close to guaranteed to fail by construction. Section 3.
6. **Extend the FOMC no-entry window to cover the press conference** (13:45 ET until the end of the day's entry window, effectively to 15:15 ET). The 15-before/30-after window ends right as the second volatility spike begins. Section 1, row 6.
7. **Drop the manual issuer-IR earnings-date curation.** The calendar is not an entry authority, so unknown dates should fail closed only for multi-day holds. Use a free API as advisory input. Section 1, row 5.
8. **Resolve whole-share problems before freezing the epoch.** At $10k, a 2.5% multi-day cap is $250, and 5% is $500. That excludes many large caps, and probably SPY itself for the matched-SPY control (SPY's price is in the hundreds of dollars; not looked up). Use fractional or notional sizing in the shadow ledger, or a larger modelled account. Section 3.

## 1. The 15 defaults

### 1. Account size: $10,000 modelled; paper equity set to intended capital
**Verdict: OWNER CALL.** Recommended default stays as written.
- The plan's approach is right (never use Alpaca's arbitrary paper balance as the risk basis). Whether the paper equity is $10k or $25k+ is a personal capital decision.
- PDT is no longer a reason to pick $25k (per the architecture review's FINRA Notice 26-10 finding).
- Costs at $10k, calc: Claude at $65-85/mo is 7.8-10.2% of $10k per year. Adding SIP ($165-185/mo total) is 19.8-22.2% per year. See section 2 for break-even equity.
- Sources: [Alpaca paper trading docs](https://docs.alpaca.markets/us/docs/paper-trading); [Alpaca market data plans](https://docs.alpaca.markets/us/docs/about-market-data-api); [FINRA RN 26-10](https://www.finra.org/rules-guidance/notices/26-10/) (as relayed by the architecture review; not re-fetched).
- Unverified: whether a paper account can be created or reset at an arbitrary starting balance.

### 2. Long-only versus shorting: long-only first
**Verdict: KEEP.** Add an exploratory shadow-only short book on negative-surprise events, with a borrow-fee haircut. It costs no capital and tells you how much edge long-only forfeits.
- Lopez-Lira & Tang (overnight news, GPT-4): long leg 8 bps/day (Sharpe 0.78), short leg 26 bps/day (Sharpe 2.01), combined 34 bps/day. Long-only keeps roughly a quarter of the headline edge. The paper says predictability is stronger on the short side.
- Paper shorts are flattered because borrow fees are not modelled ("coming soon").
- Shorting needs a margin account and adds tail risk the plan excludes.
- The 2026 drift paper's abstract does not split long and short legs.
- Sources: [Lopez-Lira & Tang v6](https://arxiv.org/html/2304.07619v6); [Alpaca paper trading docs](https://docs.alpaca.markets/us/docs/paper-trading); [Kargarzadeh et al. abstract](https://arxiv.org/abs/2608.14014).

### 3. Initial universe: up to 25 liquid stocks plus SPY and held names
**Verdict: CHANGE.** Recommend about 100-150 liquid names (for example the S&P 100 plus the most liquid mid-caps), with a price filter so one share fits the position cap.
- Event count, rough calc (my estimate, unverified): 25 names x 4 earnings per year x 0.5 year is about 50 earnings events. Add guidance events and roughly 15-30 analyst target/rating actions per name per year. The total is a few hundred events in six months, clustered on earnings days. That is well under the "4 trades/day" implied sample of 504.
- The 30-symbol limit applies to real-time price stream subscriptions on the Basic plan. It does not force a small universe. Subscribe to quotes only for held names, active opportunities and SPY, and fetch snapshots at decision time. The news subscription in Alpaca's example is `news: ["*"]`. Whether news counts against the 30-symbol cap is not stated; unverified.
- A 25-name universe with 3 held names outside it plus SPY already reaches 29 of 30 symbols if everything is streamed.
- Sources: [Alpaca market data plans](https://docs.alpaca.markets/us/docs/about-market-data-api); [Alpaca news streaming](https://docs.alpaca.markets/us/docs/streaming-real-time-news); Lopez-Lira & Tang used 4,123 companies ([arXiv](https://arxiv.org/html/2304.07619v6)).

### 4. IEX versus SIP: IEX for engineering, SIP for the formal epoch if available
**Verdict: CHANGE.** Recommended: run the formal epoch on real-time IEX, labelled IEX-only. Use free historical SIP older than 15 minutes for audit and marking. Revisit SIP only if the pre-API-cost result is promising, or if a funded live account comes with the entitlement.
- Basic is free, IEX-only, with 30 stream symbols, 200 historical calls/min, and historical data restricted to the latest 15 minutes (this restriction implies older SIP history is allowed; the page does not label it that way, so partly unverified). Algo Trader Plus is $99/month, all exchanges, unlimited symbols, 10,000 calls/min.
- Paper-only accounts get IEX data only.
- IEX is a small slice of volume: about 3.1-3.4% of consolidated volume in 2025 (Rosenblatt), and about 3.2% overall per IEX itself. Last-trade prints can be sparse for less liquid names. Quote quality for liquid large caps is usually adequate for a 15-minutes-after-news strategy, but there is no measurement of that here.
- Paper fills happen against NBBO. The docs do not say which feed the simulator uses; unverified.
- The strategy enters 15 or more minutes after the headline, so free SIP history (older than 15 min) covers the reference prices for post-hoc analysis of any entry.
- $99/mo is 11.9% of $10k per year before a single trade.
- Sources: [Alpaca market data plans](https://docs.alpaca.markets/us/docs/about-market-data-api); [Alpaca paper trading](https://docs.alpaca.markets/us/docs/paper-trading); [Rosenblatt Nov 2025 volumes](https://www.rblt.com/market-structure-reports/us-securities-volumes-november-2025); [Rosenblatt Mar 2025](https://www.rblt.com/market-structure-reports/us-securities-volumes-march-2025).

### 5. Missing earnings/calendar coverage: verified issuer dates; missing dates disable affected eligibility
**Verdict: CHANGE (simplify).** Recommended: drop manual issuer-IR date curation. Use a free earnings-calendar API as advisory input, and fail closed (no multi-day hold) when the next earnings date is unknown or within the hold window.
- Entries are authorised by primary-feed news, not by a calendar (plan section 3, Phase 1). The calendar only matters for avoiding a multi-day hold across an unrelated earnings release. For a 3-session hold on a name that just reported, the next report is about a quarter away. For intraday analyst actions it barely matters.
- Free options and their reliability:
  - SEC EDGAR submissions API: real-time with typical processing delay under a second. It reports filings (8-K Item 2.02) after the fact, so it is a trigger cross-check, not a forward calendar. Source: [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). Rate limits and user-agent rules were not on that page; unverified.
  - Finnhub free tier is 60 calls/min per one comparison source. Whether `/calendar/earnings` is on the free tier was not confirmed, and the pricing page I fetched did not list endpoints; unverified.
  - Nasdaq's public earnings calendar endpoint is undocumented, so it can change without notice. Source: the search results for the earnings-calendar query (third-party wrappers only; weak).
  - FMP's free tier reportedly gives 250 calls/day; calendar inclusion unconfirmed.
- The plan's choice of issuer-IR pages needs per-company maintenance that does not scale to a 100+ name universe.

### 6. FOMC risk window: no new entries from 15 min before to 30 min after the statement
**Verdict: CHANGE.** Recommended: no new entries from 13:45 ET until the end of the day's entry window (15:15 ET given the plan's 45-minutes-before-close cutoff). Existing protective management continues.
- The statement is at 2:00 pm ET, with a sharp volatility rise. The press conference at 2:30 pm brings a second rise. NYSE's analysis of July 2019 showed quoted-volume up 189% from 2:30-2:55 pm, matching the statement-time levels. The plan's window ends at 14:30, exactly when the second spike starts.
- Calendar source is reliable: the Fed publishes 2026 and 2027 dates (2027 tentative) and warns of other meetings "as needed". Source: [Federal Reserve FOMC calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm). The Fed page I fetched did not state the release time. The 2:00/2:30 times come from the Fed-sourced and NYSE material in [NYSE note](https://www.nyse.com/data-insights/market-reactions-after-fed-rate-cut) and [Liberty Street](https://libertystreeteconomics.newyorkfed.org/2013/11/a-way-with-words-the-economics-of-the-feds-press-conference).
- Cost to the experiment is small: eight meeting days a year, and the window removes only afternoon entries on those days.
- Not covered: 8:30 am data releases (CPI, jobs) fall before the 9:45 ET earliest entry. No evidence was gathered on pre-announcement drift.

### 7. Numerical news coverage: conservative templates; abstentions are visible lost coverage
**Verdict: KEEP.** Add a week-one gate: report the share of eligible hard-number events the parser handles. If coverage is low, sample size (and therefore power) falls with it.
- Sound design principle: the rules-only control must not use LLM-extracted facts.
- No source gives a benchmark for headline-parse coverage on Benzinga text. Unverified.

### 8. Multi-day exposure: earnings/guidance only, smaller size, three-session max
**Verdict: KEEP.**
- Supporting: quantified fundamental news (earnings, guidance, dividends, analyst actions) keeps drifting for weeks; soft news reverses. The move at the close of publication day is about 2.8x the 20-day value. This is one 2026 preprint, read from the abstract only. It reports abnormal returns, with no costs and no long/short split, so treat it as medium weight.
- Against: post-earnings drift in large caps looks weak in recent data. A 2022-2024 S&P 500 study found PEAD small and benchmark-sensitive. Martineau (2022) argued large-cap PEAD has been essentially absent since 2006. A 2025 paper reports PEAD persists when the strategy is run properly on 2001-2024 data. The details of those were not retrieved.
- A 3-session cap with 2.5% size is a sensible compromise. Pre-register an intraday-only variant (same events, exit at close) as a shadow comparison so the multi-day premium is measurable.
- Sources: [Kargarzadeh et al. abstract](https://arxiv.org/abs/2608.14014); search summary pointing to [S&P 500 PEAD research](https://anderson-review.ucla.edu/is-post-earnings-announcement-drift-a-thing-again/) and SSRN 5930255 (not opened).

### 9. Minimum hold versus protection
**Verdict: KEEP.** Protective stops, precommitted take-profit and forced exits must be exempt. No external evidence needed.

### 10. PC outage at close
**Verdict: KEEP.** Recording a breach and relying on GTC bracket protection is the honest paper-phase default. Two cheap improvements are worth evaluating in Phase 0:
- Alpaca supports market-on-close (`cls`) orders, accepted until 3:50 pm ET. Whether a CLS sell can coexist with the bracket's stop and take-profit legs on the same shares was not stated in the docs I fetched; verify in paper.
- Brackets are DAY or GTC, extended hours unsupported, and legs carry do-not-reduce/do-not-cancel instructions.
- An always-on close supervisor stays a precondition for live intraday use, as the plan says.
- Source: [Alpaca orders docs](https://docs.alpaca.markets/us/docs/orders-at-alpaca).

### 11. Partial entries during outages
**Verdict: KEEP.** Paper also randomly partial-fills about 10% of orders for random sizes, so the gap will be exercised constantly. Source: [Alpaca paper trading](https://docs.alpaca.markets/us/docs/paper-trading).

### 12. Statistical success: six months is burn-in; no automatic promotion
**Verdict: CHANGE.** The spirit is right. The decision rule needs a power statement.
- Calc (80% power, two-sided 5%, assumed per-trade return sd of 2.5%; the sd is my assumption, not measured):
  - 126 trades: detect about 62 bps/trade mean edge versus zero.
  - 250 trades: about 44 bps.
  - 504 trades (the 4/day ceiling): about 31 bps.
  - Needed trades for 30 bps: about 545. For 15 bps: about 2,180. For 10 bps: about 4,900.
- A Claude-minus-rules difference is likely much smaller than an edge versus zero. At 15 bps it needs about 2,200 paired trades; six months does not get there.
- The daily-series Newey-West test has about 126 observations, many with zero exposure and possible zero variance. Harvey and Liu: t is roughly Sharpe x sqrt(years), so t=2 over half a year needs Sharpe of about 2.8.
- Recommended changes before freezing the first epoch:
  1. Write the minimum detectable effect and expected power into `docs/EXPERIMENT.md`.
  2. Make a clustered-by-day, event-level paired comparison co-primary with the daily series.
  3. Add a third outcome, "underpowered; continue to a larger event count", and a futility rule (stop early only for safety or clearly negative bounds).
  4. Keep multiple-testing accounting as planned.
- Sources: [Harvey & Liu, Backtesting](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF) (as relayed by the architecture review); [Harvey, Liu & Zhu](https://nber.org/papers/w20592).

### 13. Judge value: Haiku veto-only judge
**Verdict: KEEP.** Cost is about $0.015/day, and vetoed trades are kept as shadow outcomes, so nothing is lost.
- Risk: a weaker model vetoing a stronger model's analysis has no supporting trading evidence, and every extra filter reduces the scarce sample. The architecture review found no trading study that isolates what a judge stage adds.
- Source: architecture review section 5, item 3.

### 14. Ollama: interface only now
**Verdict: KEEP.** On the plan's own numbers, 900 triage jobs a day cost $0.27 on Haiku 5.5. The $0.10/$0.50 per million token price was verified in the architecture review. A local model saves almost nothing and adds hardware, ops and an evaluation burden. Consider whether even the provider-neutral interface is needed now; `CLAUDE.md` says no speculative modules, and a plain function seam would do.

### 15. Tiny live experiment
**Verdict: OWNER CALL.** Default off, with a month-2 consideration, is sound. Whether to fund real money, and how much, is personal.
- Slippage measurement is statistically cheap: per-fill slippage varies by a handful of bps, so around 50-100 fills pin the mean to roughly one bp (calc, assumed sd of 5-10 bps). That is far fewer trades than edge detection needs.
- Alpaca paper does not model latency slippage, market impact, queue position or price improvement, and the fills are optimistic. A live sample is the only way to calibrate the haircut.
- Side benefit: a funded live account may unlock the SIP entitlement. The architecture review listed this as open.
- Source: [Alpaca paper trading](https://docs.alpaca.markets/us/docs/paper-trading).

## 2. Economics: can a $10k account carry Claude's costs?

Plan figures: Claude $65-85 per 21-session month; $165-185 including SIP.

| Cost basis | Per year | As a share of $10k |
|---|---|---|
| Claude only ($65-85/mo) | $780-1,020 | 7.8-10.2% |
| Claude plus SIP ($165-185/mo) | $1,980-2,220 | 19.8-22.2% |

Per-trade view at $500 positions (5% of $10k), using $75/mo:

| Trades/month | Claude cost per trade | In bps of a $500 position |
|---|---|---|
| 21 | $3.57 | 71 |
| 42 | $1.79 | 36 |
| 84 (cap) | $0.89 | 18 |

The only published after-news edge (Lopez-Lira & Tang) is roughly 30-50 bps gross per trade, and it decayed from Sharpe 6.5 to 1.2 over 2021-2024. It becomes unprofitable at 20 bps round trip. So at $10k, Claude's cost is about the size of the whole gross edge per trade.

Break-even equity (calc): monthly cost divided by (trades per month x 5% position x net edge per trade). Net edge is after trading costs.

| Net edge/trade | Trades/month | Claude only ($75) | Claude plus SIP ($175) |
|---|---|---|---|
| 30 bps | 84 | $6k | $14k |
| 30 bps | 42 | $12k | $28k |
| 30 bps | 21 | $24k | $56k |
| 15 bps | 42 | $24k | $56k |
| 10 bps | 42 | $36k | $83k |

Conclusion: at $10k, API cost is a very hard hurdle but not strictly impossible in the best case (30 bps net, 84 trades). In realistic cases it is not clearable. The system is a signal test, not a P&L generator, at this size. Recommend:
- Make the primary result "excess return before Claude/data cost", with all costs reported separately. This is what the plan already does for accounting; it should be the stated decision basis.
- Publish break-even equity as a secondary result.
- Model the intended real capital (item 1) so position caps are not distorted.

Caveat: the cost figures are the plan's modelled estimates, not measured. The architecture review verified the Anthropic per-token prices.

## 3. Phase 0 limits table

| Limit | Default | Verdict | Reason |
|---|---|---|---|
| Daily entries | 4 per session | KEEP | Overtrading is the most-reported LLM-trading failure (TradeTrap: trades 47 to 391, return 7.81% to 0.89%). It is not the binding constraint on sample size; the universe is. Source: [TradeTrap](https://arxiv.org/pdf/2512.02261), via the architecture review. |
| Concurrent exposure | 3 positions, 1 per symbol | KEEP | Consistent with 15% gross at 5% each. Three-session holds will often occupy slots and cut entries; track missed opportunities. |
| Position notional | 5% intraday, 2.5% multi-day | KEEP, with whole-share caveat | Practitioner norm is about 1% account risk per trade (often 0.5-2%). Here risk is about 0.10% (5% x 2% stop), far below that. Fine for a signal test. At $10k these are $500 and $250, which excludes high-priced stocks and likely SPY. Fix via a price filter and fractional shadow sizing, or a larger modelled account. Fractional orders support only DAY TIF, and I could not confirm bracket support for fractional or notional orders. Source: [Alpaca orders](https://docs.alpaca.markets/us/docs/orders-at-alpaca), [Alpaca fractional trading](https://docs.alpaca.markets/us/docs/fractional-trading) (summary only). |
| Gross exposure | 15% | KEEP | Equals 3 x 5%. |
| Planned stop risk | 0.25% of equity | KEEP | Non-binding: 5% x 2% stop is 0.10%, so the share-count constraint from notional always bites first. Harmless backstop if stops are widened later. Gaps are not covered. |
| Turnover | 20% of start-of-session equity | KEEP | Equals 4 x 5%. Redundant with the entry cap, but a second independent guard. |
| Daily loss halt | 1% net MTM | KEEP | Source says the norm is 3x per-trade risk, often stated as 3% of the account. 1% is conservative versus 3%. Realistic max loss from stops on 15% gross is about 0.3% plus costs, so this only fires on gaps or bugs. It is an anomaly tripwire, not a behavioural limiter. Source: [Tradezella](https://www.tradezella.com/blog/day-trading-risk-management). |
| Cooldown | 60 min after flat | KEEP | Fine. |
| Minimum hold | 30 min for discretionary exits | KEEP | Fine. |
| Fixed stop/target | 2% / 4% (not in the table, plan Phase 0) | KEEP, calibrate before freeze | A 2% stop may sit inside normal post-news noise for single stocks, so many trades could stop out on volatility. Calibrate against the week-one recording, not after the epoch starts. Evidence is reasoning only; no source gathered. |
| Per-fill haircut | 15 bps (plan Phase 4) | CHANGE | Recommend 5 bps primary with 10/15/20 as sensitivities. For liquid large caps with $500 orders, half-spreads are a small fraction of 15 bps. The only published edge fails at 20 bps round trip; 15 per fill is 30 round trip. Replace the guess with measured slippage via the tiny-live experiment. Source: [Lopez-Lira & Tang](https://arxiv.org/html/2304.07619v6). |

## 4. Alpaca specifics, in one place

| Question | Answer | Status |
|---|---|---|
| Plans and prices | Basic free: IEX only, 30 stream symbols, 200 hist calls/min, historical latest-15-min restriction. Algo Trader Plus $99/mo: all exchanges, unlimited symbols, 10,000 calls/min | Verified: [market data docs](https://docs.alpaca.markets/us/docs/about-market-data-api) |
| Paper data | Paper-only accounts get IEX only | Verified: [paper docs](https://docs.alpaca.markets/us/docs/paper-trading) |
| Paper realism | No latency slippage, impact, queue position or price improvement; no liquidity check; random partial fills 10% of the time; dividends not simulated; no borrow fees | Verified: same page |
| News source | Articles carry a `source` field, example "benzinga"; one sample shows "fiscal.ai", so sources can vary | Verified: [news streaming](https://docs.alpaca.markets/us/docs/streaming-real-time-news). The plan's "Benzinga only" filter must check the field |
| Is news on the free plan? | The plan pages do not mention news by plan. An older Alpaca blog described a free news tier; the search tool said it is likely outdated | Unverified. Test with a real paper-account key in Phase 0 |
| News REST delay | Without "real-time access", the default `end` is 15 minutes before now | Verified wording: [news REST](https://docs.alpaca.markets/us/reference/news-3). Suggests a plan-dependent delay on REST backfill. Measure it |
| News volume | About 600-900 stream headlines per day, 130+ per day in REST history (older blog) | Weak: [Alpaca blog via search](https://alpaca.markets/blog/introducing-news-api-for-real-time-fiancial-news/) |
| Bracket orders | DAY or GTC; no extended hours; legs use DNR/DNC | Verified: [orders docs](https://docs.alpaca.markets/us/docs/orders-at-alpaca) |

## 5. Not verified

- Whether the Alpaca free plan includes the Benzinga stream, and whether the news subscription counts against the 30-symbol cap.
- Which feed the paper-fill simulator uses (NBBO, but whose quotes).
- Free-tier terms for Finnhub's earnings endpoint; reliability numbers for any free earnings calendar.
- SEC rate-limit and user-agent rules (that page did not state them).
- Whether bracket orders work with fractional or notional sizes today; whether a CLS order can coexist with bracket legs.
- Whether a paper account can start at a custom balance; whether a paper-only login can buy Algo Trader Plus.
- Long-versus-short split and net-of-cost results for the 2026 drift preprint (abstract only). The details of the 2025 PEAD papers.
- Actual event counts for a 25-name versus 100-150-name universe. The ~400-600 figure is my estimate.
- The per-trade return sd (2.5%) behind the power numbers; it is an assumption, to be replaced by week-one recorded data.
- Claude cost per escalation (modelled, not measured), and the Anthropic prices (relayed from the architecture review, not re-fetched today).
- SPY's current price (assumed to exceed $500; not looked up).

## 6. Sources

- Alpaca market data plans: https://docs.alpaca.markets/us/docs/about-market-data-api
- Alpaca paper trading: https://docs.alpaca.markets/us/docs/paper-trading
- Alpaca orders: https://docs.alpaca.markets/us/docs/orders-at-alpaca
- Alpaca news streaming: https://docs.alpaca.markets/us/docs/streaming-real-time-news
- Alpaca news REST: https://docs.alpaca.markets/us/reference/news-3
- Alpaca news API intro (older): https://alpaca.markets/blog/introducing-news-api-for-real-time-fiancial-news/
- Alpaca fractional trading: https://docs.alpaca.markets/us/docs/fractional-trading
- Lopez-Lira & Tang v6: https://arxiv.org/html/2304.07619v6
- Kargarzadeh et al.: https://arxiv.org/abs/2608.14014
- PEAD research summary: https://anderson-review.ucla.edu/is-post-earnings-announcement-drift-a-thing-again/
- Federal Reserve FOMC calendar: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
- NYSE FOMC reaction note: https://www.nyse.com/data-insights/market-reactions-after-fed-rate-cut
- Liberty Street, Fed press conference: https://libertystreeteconomics.newyorkfed.org/2013/11/a-way-with-words-the-economics-of-the-feds-press-conference
- SEC EDGAR APIs: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- Rosenblatt volumes: https://www.rblt.com/market-structure-reports/us-securities-volumes-november-2025 and https://www.rblt.com/market-structure-reports/us-securities-volumes-march-2025
- Tradezella day trading risk management: https://www.tradezella.com/blog/day-trading-risk-management
- Harvey & Liu: https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF
- Harvey, Liu & Zhu: https://nber.org/papers/w20592
- TradeTrap: https://arxiv.org/pdf/2512.02261
- Internal: `docs/research/2026-11-02-architecture-soundness.md`, `docs/plans/2026-11-02-build-plan.md`
