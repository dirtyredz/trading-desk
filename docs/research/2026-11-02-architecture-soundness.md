# Is the event-triggered LLM retail trading architecture sound?

Adversarial investigation, 2026-11-02. An optimist and a pessimist researcher each ran two rounds, and the director spot-checked the decisive sources.

## 1. Question and the decision it feeds

**Question:** Is the proposed design sound for a US retail trader, and has anyone built the same pattern? The design is:

- Alpaca websocket watchers;
- deterministic gates and a daily budget;
- a local 8–14B triage model;
- a Claude chain of gatherer, analyst, then judge;
- a deterministic executor with hard limits;
- 6+ months of forward paper trading against SPY, then a small live account;
- holds from intraday to a few hours.

**Decision:** build it as designed, or change it first.

**What would settle it:**

1. Prior-art pipelines and their *forward* (uncontaminated) results.
2. How fast news is priced in, compared with a pipeline that takes minutes.
3. Measured value of debate and judge stages.
4. Small-LLM triage recall.
5. Statistical power of 6 months.
6. How realistic Alpaca paper fills are.

## 2. Bottom line

**Verdict: SOUND WITH CHANGES.** The changes are material, not cosmetic.

- **Confidence: High** that the *engineering and safety* design is sound. That covers the deterministic executor, hard limits, web-readers without order permissions, no news backtests, and forward testing. Both sides and all the prior art agree.
- **Confidence: Medium-High** that, *as specified*, the system cannot answer the question the owner actually cares about: "does Claude add an edge?" Three reasons:
  1. **No edge hypothesis is stated.** Published evidence points to a *specific* edge: interpreting news and holding through the drift afterwards, strongest for quantified fundamental news. That edge partly conflicts with "flat by close".
  2. **Six months of optimistic paper fills cannot separate skill from luck.** It would take an annualised Sharpe of about 2.8 to reach t = 2.
  3. **On a small account, Claude cost plus data cost can exceed any plausible edge** unless calls are routed to cheap model tiers and kept rare.

Treat the 6 months as an **engineering burn-in and a test of a stated hypothesis**, not as proof of profit. The base rate from every live LLM-trading study is "about buy-and-hold or worse after costs".

## 3. The case for (claims that survived scrutiny)

- **The pattern is established and the safety design matches what others converged on.**
  - TradingAgents ([arXiv 2412.20138](https://arxiv.org/html/2412.20138v4), PRIMARY) uses the same structure: analysts, then researcher debate, then trader, then a risk team.
  - FINCON ([arXiv 2407.06567](https://arxiv.org/abs/2407.06567), PRIMARY, NeurIPS 2024) uses a manager–analyst hierarchy with a risk-control step that critiques itself.
  - "LLM proposes, deterministic code disposes" is the norm among practitioners. Many Alpaca hackathon builds use it ([lablab.ai](https://lablab.ai/ai-hackathons/alpaca-ai-trading-agents-hackathon/trade-pilot/tradepilot-ai), SECONDARY, Sep 2026).
  - HKUDS AI-Trader, a live benchmark free of training-data contamination, finds that **risk control determines how robust results are** and that general intelligence does not become trading skill ([arXiv 2512.10971](https://www.arxiv.org/pdf/2512.10971), PRIMARY, Dec 2025). That directly supports the hard-limit executor.
- **Refusing news backtests is correct.** FinMem, FinAgent, FINCON and TradingAgents all report results from backtests that fall inside their models' training windows. Newer benchmarks moved to live or post-cutoff testing for that reason:
  - StockBench ([arXiv 2510.02209](https://arxiv.org/abs/2510.02209v1), PRIMARY);
  - LiveTradeBench ([arXiv 2511.03628](https://arxiv.org/html/2511.03628v1), PRIMARY);
  - AI-Trader.

  TradingAgents' buy-and-hold baseline is also disputed (claimed −5.23% vs about +9% actual), and its reported Sharpe is 8.21 ([dev.to](https://dev.to/trow126/the-most-starred-llm-trading-paper-claims-buy-and-hold-lost-523-it-actually-gained-912-1jj6), WEAK).
- **A real LLM news signal exists after the training cutoff,** at the intraday-to-next-day horizon.
  - Lopez-Lira & Tang v6 ([arXiv 2304.07619v6](https://arxiv.org/html/2304.07619v6), PRIMARY, 2025-10-28; spot-checked by the director) used GPT-4 on post-cutoff headlines from Oct 2021 to May 2024.
  - Returns in the first 1–15 minutes after release are *insignificant*.
  - From **15 minutes after release to the close**, the coefficient is 0.189 (t = 5.12). The intraday drift strategy's Sharpe is 2.63 before costs.
  - Gao, Jiang & Yan ([arXiv 2512.23847](https://arxiv.org/html/2512.23847), PRIMARY) find that Llama-3.3-70B's next-day prediction holds in a post-cutoff 2024 window, with memorisation near zero (t = 6.47).
- **Holding for hours does not need speed.** The design's minutes-long latency is acceptable *if* the target is drift after the first reaction:
  - Lopez-Lira & Tang show no tradable effect in the first 15 minutes but significant drift afterwards.
  - Kargarzadeh et al. ([arXiv 2608.14014](https://arxiv.org/abs/2608.14014), PRIMARY, v2 2026-10-18; 4.57M articles, 2023–26) find *quantified fundamental* news keeps drifting for weeks. Earnings, guidance, dividends and analyst actions are the examples.
- **Closest real-money precedent: "Claude Portfolio on Autopilot"** (AI Finance Labs / Lopez-Lira).
  - Claude Code on Opus 4.6 does research twice a week on about 15 names, and **a human makes the final call**.
  - It reports +19.04% against SPY's +12.24% from 2026-03-03 to 2026-08-04 ([explainx](https://explainx.ai/blog/claude-portfolio-autopilot-ai-trading-experiment-august-2026), SECONDARY, self-reported).
  - It is the only multi-month live Claude result found, but it is not event-triggered and not intraday.
- **Small local models can classify financial text.**
  - Zero-shot Qwen3-8B and Llama3-8B beat FinBERT on most FPB/FiQA settings ([arXiv 2512.00946](https://arxiv.org/html/2512.00946v1), PRIMARY).
  - Fine-tuned 8B models reach about 84–97% on FPB ([FinLoRA](https://finlora-docs.readthedocs.io/en/latest/_static/tables/general_result.html), PRIMARY).
  - LLM relevance judges agree well with TREC assessors and lean lenient ([UMBRELA, arXiv 2406.06519](https://arxiv.org/abs/2406.06519), PRIMARY), which favours recall.
- **Regulation no longer blocks small-account intraday trading** (see section 8).

## 4. The case against (claims that survived scrutiny)

| # | Claim | Severity | Evidence |
|---|---|---|---|
| 1 | **No live LLM trading system has a verified, after-cost edge.** | Critical (base rate) | FINSABER: LLM advantages fade over 20 years and 100+ symbols; models are too conservative in bull markets and too aggressive in bear markets ([arXiv 2505.07078](https://arxiv.org/abs/2505.07078), PRIMARY). StockBench: most models fail to beat buy-and-hold (PRIMARY). Alpha Arena S1: 4 of 6 lost money, and Claude Sonnet 4.5 ended at about $5,799 from $10k ([Forklog](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/), SECONDARY). Karaoglu & Gowda: zero-shot news-to-return prediction does not beat simple baselines ([arXiv 2606.12210](https://arxiv.org/abs/2606.12210), PRIMARY). |
| 2 | **The best documented post-cutoff signal is decaying and fragile to costs.** | Serious | Lopez-Lira & Tang v6 (director-verified). Sharpe by year: 6.54 (Q4 2021), 3.68 (2022), 2.33 (2023), 1.22 (Jan–May 2024). Still above 100% cumulative return at 10 bps round trip; **unprofitable at 20 bps**. **The short leg carries it**: 26 bps/day (Sharpe 2.01) vs 8 bps/day (Sharpe 0.78) for the long leg. Small caps are stronger. All three conditions are hard for a long-biased retail trader. |
| 3 | **Six months cannot separate skill from luck.** | Serious | t ≈ SR × √years ([Harvey & Liu, "Backtesting"](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF), PRIMARY). Over 0.5 years, Sharpe 1 gives t ≈ 0.71. t = 2 needs Sharpe ≈ 2.8; Harvey-Liu-Zhu's t = 3 needs about 4.2 ([NBER w20592](https://nber.org/papers/w20592), PRIMARY). Fat tails lengthen this ([Bailey & López de Prado](https://ideas.repec.org/a/rsk/journ4/2223785.html), PRIMARY). Telling a 52% win rate from 50% needs about 2,500 trades (0.02 / (0.5/√N) = 2). Nightly prompt changes count as multiple trials, so a Deflated Sharpe correction is needed ([SSRN 2460551](https://papers.ssrn.com/abstract=2460551), PRIMARY). Six months is also roughly one market regime, and FINSABER shows LLM behaviour flips with regime. |
| 4 | **Paper fills are optimistic.** | Serious | [Alpaca paper-trading docs](https://docs.alpaca.markets/docs/paper-trading) (PRIMARY, updated 2026-07-07, director-verified): no latency slippage, market impact, queue position or price improvement is modelled. Fills are against NBBO. Order quantity is not checked against available liquidity. Partial fills are random, 10% of the time. Paper-only accounts are entitled to IEX data only. The free tier is IEX-only; full SIP data is Algo Trader Plus at $99/mo ([market data docs](https://docs.alpaca.markets/docs/about-market-data-api), PRIMARY). A forum report describes paper limit orders filling 50–260 s late ([forum](https://forum.alpaca.markets/t/paper-trading-fill-delays-of-50-260-seconds-limit-orders-filled-minutes-after-price-crossed/18223), WEAK). |
| 5 | **Claude cost can exceed the edge on a small account.** | Serious (depends on tier) | Prices are director-verified on [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing) (PRIMARY, 2026-11-02): Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50 per million tokens (input/output); web search $10 per 1,000. The pessimist's *modelled* (not measured) estimate is about $0.30–0.40 per escalation on Sonnet, so $65–340/mo at 10–40 escalations a day, plus $99/mo for SIP. An optimistic +5–10%/yr edge on $10k is about $40–85/mo. |
| 6 | **Overtrading is the most-reported failure, and per-event triggering invites it.** | Serious | TradeTrap: an injected agent's trade count rose from 47 to 391 and its return fell from 7.81% to 0.89% ([arXiv 2512.02261](https://arxiv.org/pdf/2512.02261), PRIMARY). LI.FI 7-day crypto test: Claude Opus 4.6 finished last at −11.75% from churning ([li.fi](https://li.fi/knowledge-hub/we-let-5-llms-trade-crypto-autonomously-and-the-result-shocked-us), WEAK, vendor). Alpha Arena reports note overtrading. |
| 7 | **Debating copies of the same model add cost and conformity, not accuracy.** | Moderate | Majority voting explains most of debate's gains, and debate alone does not raise expected correctness ([Choi, Zhu & Li, arXiv 2508.17536](https://arxiv.org/abs/2508.17536), PRIMARY, NeurIPS 2025). Among 7–8B models: 85.5% adopt the majority answer, at 2.1–3.4x the tokens ([arXiv 2605.00914](https://arxiv.org/abs/2605.00914), PRIMARY). Correct-to-wrong flips outnumber the reverse ([Wynn et al., arXiv 2509.05396](https://arxiv.org/abs/2509.05396), PRIMARY). No trading study isolates what a judge stage adds. |
| 8 | **Injection is contained, not neutralised.** | Moderate | Separating permissions stops web-readers from placing orders. It does not stop a poisoned recommendation that stays within limits. Adversarial headlines fool FinBERT 67–99% of the time ([arXiv 2601.13082](https://arxiv.org/html/2601.13082v1), PRIMARY). |
| 9 | **Silent false negatives in triage.** | Moderate (unmeasured) | No published benchmark covers small-model *financial-headline relevance* recall. In systematic-review screening, single-model recall ranges from about 85% to 99.9% and varies by task ([ISPOR 2026 poster](https://www.ispor.org/heor-resources/presentations-database/presentation-cti/ispor-europe-2026/poster-session-3-4/open-weight-llms-run-locally-match-and-sometimes-beat-frontier-models-for-systematic-and-targeted-literature-review-abstract-screening), SECONDARY). A dropped headline leaves no trace. |
| 10 | **Hosted LLMs are not deterministic, so replay cannot reproduce decisions.** | Moderate | At temperature 0, 1,000 runs of Qwen3-235B gave 80 distinct completions, caused by changes in server batch size ([Thinking Machines, 2025-09-10](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/), PRIMARY). Replay tests the plumbing only. Every model output has to be stored verbatim. |
| 11 | **Data-path gaps.** | Low–Moderate | No published latency SLA for Alpaca's Benzinga news stream. The docs say nothing about replaying news after a websocket reconnect ([Alpaca news streaming](https://docs.alpaca.markets/docs/streaming-real-time-news), PRIMARY). |

## 5. Genuine conflicts and how I weighed them

1. **Does latency kill the edge?**
   - *Pessimist:* HFT prices news within seconds to about 100 s ([Brogaard, Hendershott & Riordan, ECB WP 1602](https://ecb.eu/pub/pdf/scpwps/ecbwp1602.pdf), PRIMARY). Chordia et al. find convergence within 5–60 min (via a [CFA digest](https://rpc.cfainstitute.org/research/cfa-digest/2005/11/evidence-on-the-speed-of-convergence-to-market-efficiency-digest-summary), SECONDARY).
   - *Optimist:* the tradable LLM effect is *after* that first reaction.
   - **The optimist wins on evidence.** Lopez-Lira & Tang directly show the first 1–15 minutes are insignificant and the 15-minute-to-close window is significant. 2608.14014 shows fundamental-news drift lasting weeks. The pessimist conceded this in round 2.
   - Consequence: the design should *not* try to race headlines, and should state that.
2. **"Flat by close" vs where the edge is.**
   - Kargarzadeh et al. find the move by the close of publication day is about 2.8x the 20-day value. Soft news overshoots and reverses; quantified fundamental news keeps drifting.
   - Both sides ended up agreeing that a blanket flat-by-close rule throws away the most persistent category.
   - **Weighed:** it is a single 2026 workshop preprint with no costs, so medium weight. It is still enough to make "allow multi-day holds for a pre-named news category, with smaller positions and gap stops" an experiment worth running.
3. **Judge: conformity vs veto value.**
   - The conformity papers mainly test 7–8B models in unguided, identical-role teams. For frontier models the damage in Wynn et al. was small.
   - Adversarial debate with a separate judge improved judge accuracy from 48% to 76% ([Khan et al., arXiv 2402.06782](https://arxiv.org/abs/2402.06782), PRIMARY, ICML 2024).
   - **Weighed:** open debate gets no support. A veto-only judge working from isolated analyses and deterministic risk fields is defensible but unproven. Making it a different model family is a reasonable but early-evidence hedge.
4. **Is cost a dealbreaker?**
   - The pessimist's figures are modelled, not measured.
   - The director verified that Haiku 5.5 costs **$0.10/$0.50 per million tokens**. That changes the picture: gathering and extraction on Haiku cost almost nothing, so cost becomes a matter of **routing and escalation rate**, not a dealbreaker.
   - The same price also makes the **local Ollama model nearly pointless on cost grounds**. Triaging about 900 headlines a day at about 500 tokens each is about 450k input tokens, roughly **$0.05/day** on Haiku 5.5 (less via Batch API).
   - The local model only makes sense for privacy or offline reasons, and it adds hardware, ops and eval burden.

## 6. Where each side overreached

**Optimist:**

- Cited TradingAgents and Kirtac & Germano (Sharpe 3.05 after 10 bps) as support. Both are backtests inside training windows, so I gave them no weight on edge.
- Treated Claude Portfolio on Autopilot as precedent. It is self-reported, about 5 months, human-decided, not intraday, and also marketing for a product. It is weak evidence that the *research* step adds value, and no evidence for autonomous event-driven decisions.
- Called LiveTradeBench positive (all 21 models made money over 50 days). It ignores costs, and I couldn't find a comparison to SPY.

**Pessimist:**

- Called "no edge hypothesis" a *dealbreaker*. It is a gap in the spec, fixable before building, and the literature supplies a candidate.
- Initially implied the news-latency gap had been measured, and that paper accounts can never get SIP data. Both were retracted in round 2.
- Used ECB/HFT price discovery to argue latency kills the design. That applies to headline racing, which this design isn't (and shouldn't be) doing.
- Leaned on Alpha Arena's −42%. That was 17 days of leveraged crypto perps with no hard executor; a 1x-margin equities system is a different risk regime. Kept only as a base-rate signal.

## 7. Top changes, ranked by impact

1. **Pre-register a falsifiable edge hypothesis and a non-LLM control.**
   - Name the news categories to trade (start with quantified fundamental news: earnings and guidance surprises, analyst actions).
   - Fix entry at 15 minutes or more after the headline, and set the holding period.
   - Fix pass/fail thresholds in advance.
   - Run two baselines in shadow: **SPY** and a **rules-only strategy on the same triggers** (e.g. trade the direction of the surprise with fixed sizing). Otherwise you can't attribute anything to Claude.
   - Allow multi-day holds *for that category only*, with smaller size and gap stops. Keep "flat by close" for everything else.
2. **Make validation statistically honest.**
   - Treat 6 months as a burn-in plus a hypothesis test, not proof.
   - Freeze model and prompt versions in dated epochs and count each change as a trial (Deflated Sharpe). No nightly prompt tweaks to the live strategy; nightly review produces *proposals* for the next epoch.
   - Charge every paper fill **at least 10–20 bps round trip** plus the spread. Lopez-Lira & Tang's edge vanishes at 20 bps.
   - Report t-stats, not returns.
   - Consider a **tiny live account early** (e.g. from month 2, minimal size) running in parallel with paper, purely to measure real slippage against paper fills.
3. **Cap trading activity deterministically in the executor.** Overtrading is the most consistent failure in live reports and injection studies.
   - Maximum trades per day.
   - Per-symbol cooldown.
   - Minimum hold time.
   - Maximum turnover.
   - A kill switch on anomalous trade-count or rejection rates.
4. **Restructure the Claude chain and route by cost.**
   - Gatherer and extraction on **Haiku 5.5**.
   - A single analyst call on **Sonnet 5.5**; Opus only for the morning plan or rare high-priority events.
   - **No open debate.** The judge is a short, veto-only call reading structured fields: thesis, deterministic risk-check results, and an exposure snapshot. Optionally use a different model family. Log the veto rate and the counterfactual P&L of vetoed trades.
   - Track **Claude plus data cost per trade** as a P&L line, with a hard monthly cap sized to the account (a few % of expected edge).
5. **Make triage recall-first, and reconsider the local LLM.**
   - Haiku 5.5 does triage for about $0.05/day. Keep Ollama only if privacy or offline operation is a requirement.
   - Either way:
     - output a graded score, not a yes/no;
     - add deterministic bypasses (held or watchlist tickers, a large price/volume move, keyword classes for earnings, guidance, FDA and M&A);
     - send a random 2–5% audit sample of rejected headlines to a stronger model to measure the miss rate;
     - set the threshold on the labelled eval for **≥95% recall**.
   - Consider anonymising the firm name in prompts to reduce bias from the model's prior knowledge of the company ([Glasserman & Lin, arXiv 2309.17322](https://arxiv.org/abs/2309.17322), PRIMARY).
6. **Harden against injection beyond separated permissions.**
   - Only primary-feed news (Alpaca/Benzinga) can *trigger* a trade; web content is context only.
   - The analyst returns schema-validated output, and the executor rejects tickers not in the triggering event or the watchlist.
   - The executor's activity caps (change 3) bound the damage from a poisoned recommendation that stays within limits.
   - Keep the planned synthetic-injection suite.
7. **Data-path robustness and audit.**
   - On every websocket reconnect, backfill via the REST news endpoint and dedupe.
   - Add staleness guards on prices and news.
   - Measure news latency (received time vs article timestamp) in week 1.
   - Decide IEX vs SIP ($99/mo) on purpose, and log which feed each signal used.
   - Store every LLM input and output verbatim. Replay tests plumbing; it cannot reproduce decisions.

## 8. Verification of the prior session's claims

| Claim | Status | Evidence |
|---|---|---|
| SEC approved FINRA's removal of the $25k PDT rule, effective 2026-06-04, and Alpaca implemented it | **CONFIRMED** | [FINRA Regulatory Notice 26-10](https://www.finra.org/rules-guidance/notices/26-10/) (PRIMARY, 2026-04-20): SEC approval 2026-04-14; intraday margin standards replace PDT; firms may phase in by 2027-10-20. [Federal Register 2026-07485](https://public-inspection.federalregister.gov/2026-07485.pdf) (PRIMARY). [Alpaca blog](https://alpaca.markets/blog/finra-retires-the-pdt-rule-introducing-alpacas-new-intraday-margin-framework/) and [changelog 2026-06-04](https://docs.alpaca.markets/us/v1.1/changelog/2026-06-04-pdt-f400e9e) (PRIMARY, company): PDT status and the $25k minimum removed on 2026-06-04. Caveat: intraday margin standards still apply. |
| Claude Sonnet 4.5 lost about 42% in Alpha Arena S1 | **CONFIRMED, secondary only** | $5,799 from $10k ([Forklog, 2025-11-04](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/)). nof1's official pages are gone, and one blog reports −30.81% ([iWeaver](https://www.iweaver.ai/blog/alpha-arena-ai-trading-season-1-results/)). Leveraged crypto perps over 17 days. |
| FINSABER, StockBench and LiveTradeBench are sceptical of LLM trading edge | **PARTLY CONFIRMED** | FINSABER and StockBench: sceptical. LiveTradeBench: mixed. All models were positive over 50 days, costs were not modelled, benchmark rank didn't predict returns, and "some LLMs effectively leverage live signals". |
| No repo has verified benchmark-beating live results over more than 6 months | **UNVERIFIED (no counterexample found)** | A negative can't be proven. Every live study found ran 17–50 days. The longest live Claude result (Portfolio on Autopilot, about 5 months, +6.8 pts over SPY) is self-reported and human-decided. |

## 9. Open questions and what would resolve them

| Open question | What would resolve it |
|---|---|
| Does the fundamental-news drift in 2608.14014 survive retail costs at a long-only, mid/large-cap tilt? | The owner's own pre-registered forward test with cost haircuts, or a follow-up paper with trading rules. |
| Actual Alpaca news latency compared with Benzinga Pro or the exchange-time reaction. | Measure in week 1. |
| Small-model *financial-headline relevance* recall. | The planned labelled eval. Nothing published exists. |
| Real cost per escalation. | Log token usage for the first 2 weeks. The figures in this report are modelled. |
| Whether a veto judge adds value. | Log vetoes and the counterfactual P&L of vetoed trades. |
| Whether a paper-only signup can buy Algo Trader Plus. | Ask Alpaca, or open a live account to get the entitlement. |
| Official Alpha Arena S1 and S1.5 numbers. | Unresolved: nof1 pages return 404, and secondary reports of S1.5 conflict. |
| FINCON's test window and backbone, and FinAgent's per-dataset Sharpe. | Unread; the PDFs didn't render. Low decision impact, since all are contaminated backtests. |

## 10. Sources

Tagged PRIMARY or SECONDARY/WEAK; access date 2026-11-02 unless noted.

**Regulatory and broker**

- FINRA RN 26-10: https://www.finra.org/rules-guidance/notices/26-10/ (PRIMARY, 2026-04-20)
- Federal Register 2026-07485: https://public-inspection.federalregister.gov/2026-07485.pdf (PRIMARY)
- WilmerHale on Rule 4210: https://wilmerhale.com/en/insights/client-alerts/20260423-sec-approves-amendments-to-finra-rule-4210-replacing-day-trading-margin-requirements-with-a-modernized-intraday-margin-standard (SECONDARY, 2026-04-23)
- Alpaca PDT blog: https://alpaca.markets/blog/finra-retires-the-pdt-rule-introducing-alpacas-new-intraday-margin-framework/ (PRIMARY-company, 2026-06)
- Alpaca changelog: https://docs.alpaca.markets/us/v1.1/changelog/2026-06-04-pdt-f400e9e (PRIMARY)
- Alpaca paper trading: https://docs.alpaca.markets/docs/paper-trading (PRIMARY, updated 2026-07-07, director-verified)
- Alpaca market data: https://docs.alpaca.markets/docs/about-market-data-api and https://docs.alpaca.markets/us/docs/market-data-faq (PRIMARY)
- Alpaca news streaming: https://docs.alpaca.markets/docs/streaming-real-time-news (PRIMARY, updated 2026-10-29)
- Alpaca forum, paper fill delays: https://forum.alpaca.markets/t/paper-trading-fill-delays-of-50-260-seconds-limit-orders-filled-minutes-after-price-crossed/18223 (WEAK)
- Anthropic pricing: https://platform.claude.com/docs/en/about-claude/pricing (PRIMARY, director-verified 2026-11-02)

**LLM trading systems and benchmarks**

- TradingAgents: https://arxiv.org/html/2412.20138v4 (PRIMARY)
- FinMem: https://arxiv.org/abs/2311.13743 (PRIMARY; read via alphaxiv overview, SECONDARY)
- FinAgent: https://arxiv.org/html/2402.18485v2 (PRIMARY, KDD 2024)
- FINCON: https://arxiv.org/abs/2407.06567 (PRIMARY, NeurIPS 2024)
- AI-Trader (HKUDS): https://www.arxiv.org/pdf/2512.10971 (PRIMARY, Dec 2025)
- LiveTradeBench: https://arxiv.org/html/2511.03628v1 (PRIMARY, Nov 2025)
- StockBench: https://arxiv.org/abs/2510.02209v1 (PRIMARY, Oct 2025)
- FINSABER: https://arxiv.org/abs/2505.07078 (PRIMARY, 2025, v5 Feb 2026)
- TradeTrap: https://arxiv.org/pdf/2512.02261 (PRIMARY)
- Adversarial headlines: https://arxiv.org/html/2601.13082v1 (PRIMARY, Jan 2026)
- Alpha Arena S1: https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/ (SECONDARY, 2025-11-04); https://www.iweaver.ai/blog/alpha-arena-ai-trading-season-1-results/ (SECONDARY)
- Alpha Arena S1.5: https://forklog.com/en/ai-model-grok-4-2-triumphs-in-trading-tournament/amp (SECONDARY, conflicting)
- Claude Portfolio on Autopilot: https://explainx.ai/blog/claude-portfolio-autopilot-ai-trading-experiment-august-2026 (SECONDARY, 2026-08-05, self-reported)
- LI.FI crypto test: https://li.fi/knowledge-hub/we-let-5-llms-trade-crypto-autonomously-and-the-result-shocked-us (WEAK, vendor)
- r/algotrading "Nexus": https://reddit.sentinel-team.org/posts/1tdeu7b/snapshots/2026-05-15T19%3A02%3A50.96329Z (WEAK)
- TradingAgents baseline critique: https://dev.to/trow126/the-most-starred-llm-trading-paper-claims-buy-and-hold-lost-523-it-actually-gained-912-1jj6 (WEAK)
- Alpaca hackathon: https://lablab.ai/ai-hackathons/alpaca-ai-trading-agents-hackathon/trade-pilot/tradepilot-ai (SECONDARY); CLEANROOM isolation: https://lablab.ai/submissions/yy9yv6f2uwhzrsa2knwsp4f9 (SECONDARY, self-reported)

**News pricing speed and LLM signals**

- Lopez-Lira & Tang v6: https://arxiv.org/html/2304.07619v6 (PRIMARY, 2025-10-28, director-verified)
- Gao, Jiang & Yan: https://arxiv.org/html/2512.23847 (PRIMARY)
- Glasserman & Lin: https://arxiv.org/abs/2309.17322 (PRIMARY)
- Kirtac & Germano: https://arxiv.org/html/2412.19245v1 (PRIMARY, contaminated window)
- Kargarzadeh et al.: https://arxiv.org/abs/2608.14014 (PRIMARY preprint, v2 2026-10-18)
- Karaoglu & Gowda: https://arxiv.org/abs/2606.12210 (PRIMARY, 2026-06-10)
- Brogaard, Hendershott & Riordan: https://ecb.eu/pub/pdf/scpwps/ecbwp1602.pdf (PRIMARY, 2013)
- Busse & Green: https://ideas.repec.org/a/eee/jfinec/v65y2002i3p415-437.html (PRIMARY listing; full text not read)
- Chordia, Roll & Subrahmanyam: https://rpc.cfainstitute.org/research/cfa-digest/2005/11/evidence-on-the-speed-of-convergence-to-market-efficiency-digest-summary (SECONDARY digest)

**Debate, judges, triage, determinism**

- Choi, Zhu & Li: https://arxiv.org/abs/2508.17536 (PRIMARY, NeurIPS 2025)
- Bertalanič & Fortuna: https://arxiv.org/abs/2605.00914 (PRIMARY, 2026)
- Wynn et al.: https://arxiv.org/abs/2509.05396 (PRIMARY)
- Khan et al.: https://arxiv.org/abs/2402.06782 (PRIMARY, ICML 2024)
- 8B vs FinBERT: https://arxiv.org/html/2512.00946v1 (PRIMARY)
- FinLoRA: https://finlora-docs.readthedocs.io/en/latest/_static/tables/general_result.html (PRIMARY)
- UMBRELA: https://arxiv.org/abs/2406.06519 (PRIMARY)
- ISPOR screening poster: see link in section 4 (SECONDARY)
- Thinking Machines on nondeterminism: https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/ (PRIMARY, 2025-09-10)

**Statistics**

- Harvey & Liu, "Backtesting": https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF (PRIMARY, 2015)
- Harvey, Liu & Zhu: https://nber.org/papers/w20592 (PRIMARY)
- Bailey & López de Prado, minimum track record length: https://ideas.repec.org/a/rsk/journ4/2223785.html (PRIMARY)
- Deflated Sharpe: https://papers.ssrn.com/abstract=2460551 (PRIMARY)
