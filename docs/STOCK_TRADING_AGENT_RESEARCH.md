# A fast stock-trading agent: what to build, what to test, and when not to trade

**Research date:** 19 December 2026 · **Repository baseline:** [`cc8cf72`](https://github.com/MKSaber/ai-trader/tree/cc8cf72085d84c201bd66cae99025a074e0d438c) · **Decision:** build a research and paper execution prototype; **do not enable autonomous live orders yet**.

This study assumes one person's own GBP account, the existing £20,000 and £100,000 research books, and liquid London-listed cash equities. “Sell” means reduce or close a holding. Shorting, leverage, derivatives and managing other people's money are separate projects. All session times below are Europe/London (GMT/BST as applicable).

## 1. Decision in one page

**Build a system that can decline a trade.** A stock can move violently in both directions and finish where it started. Predicting a large move, predicting which side to take, and actually getting filled at a profit are three different problems. Optimise the last one. A model that is right 70% of the time can still lose money.

| Decision | Recommendation | What could reverse it |
|---|---|---|
| Market and horizon | Start with liquid SETS stocks. Monitor the whole continuous session. Refresh features on market events; evaluate 5-minute setups for a 30-minute hold. Compare with the current hourly rules and a separately specified longer hold. | If costs absorb the move, lengthen the horizon or reject the strategy. Do not force more trades. |
| Prediction | Forecast movement size against a time-of-day baseline, then estimate the distribution of executable returns. Start with simple statistics, logistic regression and small LightGBM models. | A more complex model earns its place only by improving unseen, cost-adjusted results at measured latency. |
| Execution | Test **NautilusTrader + Interactive Brokers (IBKR) Gateway paper**, behind a broker-independent risk check. Keep the official TWS API as a reference for adapter tests. | No written permission for the use of data, unsuitable contract support, unreliable recovery or uneconomic charges means no live rollout. |
| Broker to exclude | Do **not** connect an autonomous strategy to Trading 212 under the terms reviewed. Its API can place orders, but the terms prohibit algorithmic trading. | Reconsider only if binding terms applicable to the account explicitly permit this use. |
| Speed | Replace history polling and repeated scans with a subscribed feed and bounded per-symbol state. Aim initially for **p99 ≤ 20 ms from local receipt to order handoff**, measured under load. | This is a proposed engineering budget, not observed end-to-end latency. If a signal dies before an order can arrive, discard it. |
| Accuracy | Measure probability calibration, precision at a stated trade frequency and **net portfolio returns after costs**, with uncertainty. | The winning configuration must beat simple alternatives on data never used to select it. A backtest win alone is insufficient. |

Three findings change the design:

1. **Cost dominates small moves.** Under an illustrative UK fixed commission plan, a £7,000 taxable share round trip costs about **£42 (60 basis points)** before spread or slippage. A correctly forecast 0.4% rise earns only £28 gross.
2. **There is a measurable local speed opportunity.** On this machine the existing detector took **1,146 ms** for 540 synthetic bars versus **17.4 ms** for 13. Latest-bar outputs matched at 528 of 528 tested positions. This is a calculation benchmark, not a faster broker fill or evidence of trading skill.
3. **The prior winner is not independently validated.** The archived v2.6 search chose a rule using the same overlapping windows on which it was judged. The shortest top-10 result comprises just 12 trades. There is no defensible live win-rate estimate yet.

**Reading guide:** [Costs and permissions](#2-can-the-agent-legally-and-economically-trade) · [Evidence](#3-what-the-evidence-actually-predicts) · [Repository audit](#4-what-this-repository-can-and-cannot-prove) · [Open-source comparison](#5-open-source-and-public-code-comparison) · [Trading design](#6-a-testable-trading-policy) · [Speed](#7-speed-engineering-and-local-measurements) · [Validation](#8-how-to-measure-accuracy-without-fooling-ourselves) · [Rollout](#9-execution-safety-and-release-plan).

## 2. Can the agent legally and economically trade?

### Broker permission is not market-data permission

**Trading 212.** [API Terms §4.2(a), §6.2 and definitions](https://www.trading212.com/legal-documentation/API-Terms_EN.pdf) prohibit using the API for algorithmic trading, limit the licence to personal testing and cover automatic selection of initiation, timing, price, quantity or order management with limited or no human intervention. [UK Invest Terms §5.1](https://www.trading212.com/legal-documentation/uk/invest/Invest-Terms_EN.pdf) independently prohibit algorithmic use. The [order endpoints](https://docs.trading212.com/api/orders) do not override that restriction. The existing `trading212` setting is a **paper cost estimate**, not permission, connectivity or proof of execution. A token human click is not a reliable exemption.

**Interactive Brokers UK.** [IBKR's API offering](https://www.interactivebrokers.co.uk/en/trading/ib-api.php) supports automated strategies. Confirm [account prerequisites](https://www.interactivebrokers.com/docs/tws-api/doc/notes-limitations/requirements), permissions, instrument, route and supported order types on the actual account. Use a separate paper configuration. Account access, trading permission, displayed quotes, API access, and unattended machine use must each be established.

**Real-time LSE data is a potential deal-breaker.** The [GFIS subscriber agreement §4](https://gdcdyn.interactivebrokers.com/Universal/servlet/Registration_v2.formSampleView?formdb=3089) requires prior written consent for non-display use. The [API supplement](https://ndcdyn.interactivebrokers.com/Universal/servlet/Registration_v2.formSampleView?formdb=4569) permits specified own-account trading uses but does not establish unrestricted exchange rights. [LSE policy guidelines §§6–7](https://www.londonstockexchange.com/content/dam/lse/en_us/documents/pricing-and-policies/market-data-policy-guidelines-2026.pdf) explicitly include automated and semi-automated order generation, pre-trade risk checks and hosted use. Do not infer rights from being able to receive a quote.

The [August 2026 LSE price list §§2.2, 3.3.1](https://www.londonstockexchange.com/content/dam/lse/en_us/documents/pricing-and-policies/schedule-a-price-list-and-data-products-august-2026.pdf) lists annual principal non-display UK data charges of **£16,480 Level 1 / £41,200 Level 2** for 1–5 application entitlements, before VAT and applicable discounts. These are published tariffs, **not a determination of this user's bill**. Were the full Level 1 charge applicable, it alone would absorb 82.4% of £20k or 16.48% of £100k annually. [Changes were announced for January 2027](https://www.londonstockexchange.com/content/dam/lse/en_us/documents/pricing-and-policies/london-stock-exchange-customer-notification-september-2026.pdf). Get a current written quote before paying for data or engineering an order-book model.

Ask the broker and supplier in writing:

> Does this specific account and feed permit a privately hosted application to ingest real-time UK equity data, calculate signals and pre-trade risk, submit and manage orders automatically on my own account, and retain events for replay and local model training? Which exchange permissions, environments, application counts, reporting duties, retention limits and total fees apply? What changes for paper-only use?

**UK regulatory boundary.** Personal investing is not blanket authorisation. [FCA PERG 13.5](https://handbook.fca.org.uk/handbook/perg13/perg13s5) discusses own-account exemptions and exceptions including direct electronic access, market-making and high-frequency algorithmic techniques. A retail API does not by itself settle those classifications. [UK Market Abuse Regulation](https://www.fca.org.uk/markets/market-abuse/regulation) still matters: prohibit trading on inside information, misleading orders, spoofing and manipulation. Obtain specialist advice if the perimeter is unclear or the scope changes. Recheck contractual, tax and regulatory terms at deployment.

### What a trade must earn

One basis point (bp) is 0.01%. Model costs by instrument, effective date, broker plan, route and actual consideration on **each** side:

- [HMRC](https://www.gov.uk/tax-buy-shares/buy-shares-electronically): ordinary electronic purchases of existing taxable UK shares generally incur **0.5% SDRT on the purchase**, not on the sale. A `.L` ticker alone does not determine tax status. Check [growth-market conditions](https://www.gov.uk/hmrc-internal-manuals/stamp-taxes-shares-manual/stsm041270), [UK listing relief](https://www.gov.uk/government/publications/stamp-duty-reserve-tax-relief-changes/stamp-duty-reserve-tax-uk-listing-relief) and [qualifying ETF units](https://www.gov.uk/hmrc-internal-manuals/stamp-taxes-shares-manual/stsm101065) individually. An ETF comparison is a separate experiment, not a substitute stock result.
- [Takeover Panel](https://www.thetakeoverpanel.org.uk/disclosure/ptm-levy): £1.50 per qualifying contract **above** £10,000, potentially on both sides. A price move can put only one side above the threshold.
- [IBKR UK schedule](https://www.interactivebrokers.co.uk/en/pricing/commissions-stocks.php): illustrative GBP Fixed SmartRouting, 0.05% per order, £3 minimum. Other plans, splitting an order, routing and third-party charges can change the result.

**Equal purchase and sale notionals for illustration**, one qualifying contract per side, no FX. This is a cost floor under those assumptions, not an exact breakeven quote. Position size is not account size.

| Position | SDRT | Commission, both sides | PTM, both sides | Total | Floor |
|---:|---:|---:|---:|---:|---:|
| £1,000 | £5 | £6 | £0 | £11 | 110 bp |
| £5,000 | £25 | £6 | £0 | £31 | 62 bp |
| £7,000 | £35 | £7 | £0 | £42 | 60 bp |
| £10,000 | £50 | £10 | £0 | £60 | 60 bp |
| £20,000 | £100 | £20 | £3 | £123 | 61.5 bp |
| £35,000 | £175 | £35 | £3 | £213 | 60.9 bp |

Add the actual spread, price drift during latency, market impact and any FX/financing. If the simulation already buys at the ask and sells at the bid, **do not deduct the same spread again**. Account for annual data and infrastructure costs at portfolio level. A broker with a lower headline commission may have different fills, market access or automation terms.

**Accuracy example, not a forecast.** Suppose winning moves average +100 bp, losses −50 bp, and all-in variable cost is 70 bp per completed trade. The break-even win probability is `(50 + 70) / (100 + 50) = 80%`. At 70% correct the expected result is `0.70 × 100 − 0.30 × 50 − 70 = −15 bp`. With larger wins the same hit rate can be profitable. This is why neither a target win rate nor a nominal 7:1 take-profit is a sufficient objective.

### Data procurement by use

| Use | Source to evaluate | Limitation or acceptance test |
|---|---|---|
| Free development fixtures | [FI-2010 benchmark](https://arxiv.org/abs/1705.03233), [LOBSTER Nasdaq samples](https://data.lobsterdata.com/info/DataSamples.php) | Useful for parser, sequence and model tests. Finnish/US data, not evidence for modern UK fills. Check each dataset's licence. |
| Existing candle research | [yfinance](https://github.com/ranaroussi/yfinance) | Unofficial prototype feed. No guaranteed freshness, receipt history, executable quotes or queue. Never silently substitute fixtures on outage. |
| UK historical quotes and trades | [LSE Data Shop](https://www.londonstockexchange.com/content/dam/lse/en_us/documents/fact-sheets/data-shop-factsheet.pdf): Best Prices plus Tick Data; [Best Prices specification](https://www.londonstockexchange.com/content/dam/lse/en_us/documents/technical-specifications/historical-data-products-best-prices.pdf) | Best Prices is historical top of book with sizes, delivered after the fact. Acquire trade prints, corporate actions, session status and reference history too. One venue is not the complete routed market. |
| Depth or multi-venue study | LSE Rebuild Order Book or [LSEG Tick History](https://www.lseg.com/en/data-analytics/market-data/data-feeds/tick-history/tick-history-query) | Buy depth only if a Level 1 experiment justifies it. Verify message ordering, corrections, timestamp precision, gaps and depth coverage. Historical exchange time is not local receipt time. |
| UK paper stream, if licensed | IBKR [streaming data](https://www.interactivebrokers.com/docs/tws-api/doc/md/streaming-data), [tick-by-tick](https://www.interactivebrokers.com/docs/tws-api/doc/md/live-ticks), [pacing](https://www.interactivebrokers.com/docs/tws-api/doc/pacing-limitations) | Ordinary European updates are sampled at roughly 250 ms, not every event. Tick-by-tick subscriptions are limited to 5% of data lines; 100 lines imply five, not 50. Verify actual contract coverage. Reserve pacing headroom for safety actions. |
| Separate US equities study | [Alpaca feeds](https://docs.alpaca.markets/us/docs/about-market-data-api), [WebSocket](https://docs.alpaca.markets/us/docs/real-time-stock-pricing-data), [paper limitations](https://docs.alpaca.markets/us/docs/paper-trading) | Basic real-time IEX is a single venue, not consolidated SIP. Volume and quotes can differ dramatically. Paper ignores queue position, latency slippage and impact. Check UK eligibility, data rights, FX, tax and account rules separately. |

Reject stale, delayed or incomplete input for live decisions. Identify each listing by point-in-time security ID, venue, currency, price scale and broker contract ID. Keep raw execution prices separate from corporate-action-adjusted research series. Record event time, provider time if available, local receipt, sequence, session phase and revision. Synchronise cross-stock features **as received**, never with a constituent that had not yet updated.

## 3. What the evidence actually predicts

The following are **published findings**, not results of a fresh trading backtest here. Different instruments, targets, horizons, costs and sample periods prevent ranking models by their reported accuracy alone.

| Evidence | Finding and implication |
|---|---|
| [Lo, Mamaysky & Wang, Foundations of Technical Analysis](https://www.nber.org/papers/w7613) | Systematic pattern recognition found differences in conditional return distributions for some US stock shapes. This motivates objective, timestamped features, not a claim that visual patterns guarantee profits. |
| [Duvinage, Mazza & Petitjean, 2013](https://doi.org/10.1080/14697688.2013.768774) · [open copy](https://research.dial.uclouvain.be/entities/publication/bf9767ba-f070-49c4-968c-d70d94d9b123) | Five-minute candlestick rules on 30 DJIA constituents: apparent winners did not survive trading costs and data-snooping controls against buy-and-hold. Test engulfing and harami as incremental features, not automatic orders. |
| [Engle & Sokalska, 2012](https://academic.oup.com/jfec/article/10/1/54/755620) and [Volatility Forecasting with Machine Learning and Intraday Commonality](https://academic.oup.com/jfec/article/22/2/492/7081291) | Time-of-day effects and market-wide volatility matter. The latter studied 93 US stocks over 2011–21 and found gains from pooling stocks and adding market volatility. Test a seasonal baseline and pooled forecasts. Volatility has no sign. |
| [Gao et al., 2018](https://doi.org/10.1016/j.jfineco.2018.05.009) and [Li, Sakkas & Urquhart](https://doi.org/10.1016/j.finmar.2021.100619) | Opening returns predicted late-session returns in some equity markets, including evidence for the FTSE 100 index. The opening measure includes overnight movement. Separate the gap, market direction and stock residual. Index evidence is not an all-day single-stock signal. |
| [Zarattini, Barbon & Aziz, working paper](https://alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content) | In US stocks, selecting unusual relative volume changed opening-range breakout results materially. Treat this as a candidate to replicate with lagged selection, full spreads and adverse fills, not a transferable Sharpe ratio. |
| [Cont, Kukanov & Stoikov](https://arxiv.org/abs/1011.6402) | Best-quote order-flow imbalance explained short-interval price changes, especially with shallow depth. A contemporaneous relationship is not a forecast. Lag the feature and test incremental future value. |
| [DeepLOB, Zhang, Zohren & Roberts](https://arxiv.org/html/1808.03668v6) | On five liquid LSE stocks in 2017, three-class accuracy was **70.17% at 20 book events, 61.52% at 100**. The label uses smoothed midprices; the trading comparison used midprice execution and gross profits before fees. Neither number is a win rate after UK costs. Events are not seconds. |
| [Kolm, Turiel & Westray, 2023](https://doi.org/10.1111/mafi.12413) and [TLOB, 2025 preprint](https://arxiv.org/abs/2502.15757) | On 115 Nasdaq stocks, order-flow inputs were informative but the effective stock-specific horizon was about two average price changes. TLOB reports deteriorating performance with spread-aware labels. Compare against simple lagged imbalance first, and reject strategies whose edge expires before arrival. |
| [Quantifying the High-Frequency Trading “Arms Race”, QJE](https://academic.oup.com/qje/article/137/1/493/6368348) | The modal latency-arbitrage race in the LSE study lasted **5–10 microseconds**. A retail data API, remote server and routed broker order cannot credibly compete in that race. That does not preclude slower signals. |

**Research priority:** (1) volatility and liquidity gates; (2) conditional breakout versus failed-break reversal, including resistance; (3) exits and fill quality; (4) order-book timing if licensed tick data add value. Do not start with a transformer, reinforcement learning or an LLM interpreting screenshots. The numbers underlying candles contain exact prices, timing and volumes that screenshots discard.

## 4. What this repository can and cannot prove

### Two distinct systems

- **LSE Pattern Lab** has [walk-forward evaluation](../backend/app/services/eval/rolling.py), [model training](../backend/app/services/models/train.py), a [daily orchestrator](../backend/app/pipeline/orchestrator.py) and manual promotion. Its [existing diagnosis](DIAGNOSIS.md) reports roughly 50–52% rolling direction accuracy on a small **next-session** study, near or below a naive benchmark. That is not an intraday trading test. Preserve the research controls; change the label and replay engine for this question.
- **Candle Lab** has separate settings and storage. [v2.6](../candle-lab/backend/app/trade_rules.py#L285-L311) is a deterministic long-only rule, not a trained prediction model: engulfing or harami on hourly bars, prior five-bar decline ≥2%, minimum pattern range 0.3%, London **bar starts** 10:00–15:00, five-bar expiry, 7R target, stop padding, blocklist and portfolio controls. The entry trigger above the pattern high is a local breakout. **There is no independent overhead resistance or room-to-target test.** It is not the entire 08:00–16:30 continuous session, and `session_flat=False` permits overnight exposure in the portfolio simulation.

### Reanalysis of the archived experiments

The [v2.6 A/B artifact](../candle-lab/backend/artifacts/ab_patterns_v2.json) contains **20 completed candidates**, 12 positive across the six book/window combinations and seven satisfying the additional activity screen. The [script](../candle-lab/backend/scripts/ab_patterns_v2.py) declares **24** candidates, not 25 as implied by the partial log note. Its ranking omits the artifact's minimum five top-10 trades at 60 days. The stored winner is therefore not reproducible by running the script's ranking unchanged.

| Shared book | Requested days | Engulfing control: net / trades | Engulfing + harami: net / trades | Difference |
|---|---:|---:|---:|---:|
| Top 10 · £20k | 60 | £333 / 11 | £938 / 12 | +£605 |
| | 90 | £317 / 13 | £977 / 14 | +£660 |
| | 120 | £1,521 / 16 | £2,137 / 17 | +£616 |
| Top 50 · £100k | 60 | £3,483 / 18 | £6,610 / 21 | +£3,127 |
| | 90 | £1,909 / 29 | £4,564 / 33 | +£2,655 |
| | 120 | £5,710 / 34 | £11,645 / 38 | +£5,935 |

These are rounded historical paper figures, not forecasts. Each top-10 window has just **one more trade** than its control. Shared cash and position occupancy mean that the difference cannot be attributed to one particular trade without a matched ledger. The dates overlap, the books share securities, and earlier searches influenced the symbol exclusions. The control uses **patterns-v2 geometry**, not the original v2.5 fill history. The [summary](../candle-lab/backend/artifacts/golden_v26_patterns_report.json) does not supply per-trade timestamps, fills or an independent top-20 result. Do not add the rows, annualise them, infer a hit rate or call them six independent validations.

As a separate **concentration diagnostic** on the original v2.5 ledgers, subtract the best trade from reported net P&L without reallocating freed cash:

| Earlier 60-day run | Wins / losses | Series-end exits | Net | Net minus best trade |
|---|---:|---:|---:|---:|
| [Top 10 · £20k](../candle-lab/backend/artifacts/portfolio_60d_top10_cash20000_v25_summary.json) | 5 / 7 | 3 | £746.42 | −£24.72 |
| [Top 20 · £20k](../candle-lab/backend/artifacts/portfolio_60d_top20_cash20000_v25_summary.json) | 6 / 11 | 4 | £427.41 | −£223.10 |
| [Top 50 · £100k](../candle-lab/backend/artifacts/portfolio_60d_top50_cash100000_v25_summary.json) | 8 / 12 | 5 | £3,224.14 | £9.04 |

This is arithmetic sensitivity, not a counterfactual portfolio rerun or evidence that v2.6 behaves identically. A low-hit-rate strategy can rationally depend on large winners. The issue is whether there are enough independent observations to estimate that tail, and whether the exits could actually have been filled.

### Fix before using another backtest for a funding decision

| Finding from source inspection | Why it matters and required test |
|---|---|
| [Paper prices and explicit costs](../candle-lab/backend/app/paper.py#L40-L76), [entry](../candle-lab/backend/scripts/portfolio_20d.py#L275-L300) and [exit](../candle-lab/backend/scripts/backtest_20d.py#L155-L170) | Prices move adversely **and** fees deduct the same half-spread and slippage again. At 5 bp spread and 2 bp slippage this duplicates about **9 bp round trip**. Reconcile a flat-mid round trip by hand. Use either executable fills or synthetic adjustments, not both. |
| [Cost gate](../candle-lab/backend/app/trade_rules.py#L569-L581) | Uses `qty × RR × (fill − stop)` rather than actual remaining `qty × (target − fill)`. A gap up can increase calculated reward while reducing attainable upside. Reject fills at/above target; reprice risk and costs after gaps. Even fixed, this is a best-case test, not expected value. |
| [Bar ingestion](../candle-lab/backend/scripts/backtest_20d.py#L101-L131), [feed](../candle-lab/backend/app/provider.py) and [sizing](../candle-lab/backend/app/paper.py#L114-L128) | No explicit per-contract GBX→GBP conversion in this path; historical fetch labels all rows closed; quantities can be fractional. Percentage P&L can look plausible with wrong share counts. Test 1,000 shares at 250 GBX = £2,500, tick/lot rules, closed bars and corporate-action dates. |
| [Portfolio bar ordering](../candle-lab/backend/scripts/portfolio_20d.py#L120-L188) and [pending fills](../candle-lab/backend/scripts/portfolio_20d.py#L252-L305) | Exits are evaluated before a new fill, so a stop after entry within the fill bar can be missed. OHLC cannot tell event order; a stop crossed by a gap may not fill at the stop. Replay quotes and trades; otherwise report best/worst bounds and discard ambiguous edge. |
| [Runner](../candle-lab/backend/app/runner.py#L267-L376) vs [portfolio](../candle-lab/backend/scripts/portfolio_20d.py#L190-L259) | Wall-clock expiry versus counting bars, differing end-of-session logic, and no equivalent runner enforcement of all portfolio stop/cooloff/daily limits or cost gate. Repeated polls can process the same bar again. Require a single state machine with idempotent event handling and identical replay/paper decisions. |
| [Day replay](../candle-lab/frontend/src/DayReplay.tsx#L93-L134) | Labels direction as BUY/SELL, including observations that the backend filtered. Show **detected → eligible → submitted → filled** as separate states. A bearish observation is not necessarily a sale. |
| [Search harness](../candle-lab/backend/scripts/ab_patterns_v2.py#L150-L198) | Reloads overlapping windows, only caches frames, and chooses on the reporting sample. Snapshot once, count actual common sessions, cache causal features, save every trial and freeze the selection criterion before seeing results. |

These biases do not all point in the same direction. Correct the simulator before attributing improvements to a new model.

## 5. Open-source and public code comparison

**Search method.** Five GitHub repository queries, first page in descending stars, returned 189 records / **146 distinct public repositories** by repository ID. This was a metadata screen, not 146 code audits. Additional targeted lookups covered engines missed by topic tags, primary documentation, licence files, selected code and papers. Ranking below is by suitability, not popularity. No finite search covers all public repositories; private code, deleted projects and unindexed work are out of scope.

| GitHub search syntax | Items examined |
|---|---:|
| `topic:algorithmic-trading stars:>500 archived:false` | 50 |
| `topic:backtesting stars:>100 archived:false` | 50 |
| `interactive brokers in:name,description,topics stars:>50` | 30 |
| `topic:quantitative-finance stars:>500 archived:false` | 50 |
| `order book high frequency trading stars:>50` | 9 |

### Execution engines and broker libraries

| Project | Strongest use | Decision for this system |
|---|---|---|
| [NautilusTrader](https://github.com/nautechsystems/nautilus_trader) · LGPL-3.0 | Event-driven backtest, paper and live architecture with a Rust core and Python strategy interface. [IBKR adapter](https://nautilustrader.io/docs/latest/integrations/interactive_brokers/) documents LSE price magnifiers; [tagged mapping](https://github.com/nautechsystems/nautilus_trader/blob/v2.0.0rc11/crates/adapters/interactive_brokers/src/common/symbology.rs#L470-L475) includes XLON. | **First integration trial.** Pin a supported build and matching Gateway, not a floating development branch. Do not assume release-candidate features exist in stable releases. Validate quote, trigger, stop, fill, lot size, commission and GBP round trips, including broker-specific fields. |
| [QuantConnect LEAN](https://github.com/QuantConnect/Lean) · Apache-2.0 | Mature event-driven framework, particularly attractive for US equities. | Not a drop-in LSE feed. The [IBKR plugin subscription check](https://github.com/QuantConnect/Lean.Brokerages.InteractiveBrokers/blob/1cdf01584cd78c85cc2ea463ac0a1463a6722d93/QuantConnect.InteractiveBrokersBrokerage/InteractiveBrokersBrokerage.cs#L4871-L4894) restricts equity subscriptions to the USA in the inspected revision. Verify custom UK data and routing separately. [Partial fills require attention](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts). |
| [hftbacktest](https://github.com/nkaz001/hftbacktest) · MIT | Independent stress test for [latency](https://hftbacktest.readthedocs.io/en/latest/latency_models.html), [queue and partial fills](https://hftbacktest.readthedocs.io/en/latest/order_fill.html). | Use once genuine depth data exist. Replayed orders cannot change recorded history. [Connector list](https://github.com/nkaz001/hftbacktest/blob/master/connector/src/main.rs) is not an IBKR/LSE solution. |
| [IBKR TWS API](https://github.com/InteractiveBrokers/tws-api-public) · broker terms | Official interface and behavioural reference. | Fallback for a thin, directly tested adapter. Budget for event recovery, pacing and [daily restarts / weekly reauthentication](https://www.interactivebrokers.com/docs/tws-api/doc/tws-settings/daily-weekly-reauthentication). |
| [ib_async](https://github.com/ib-api-reloaded/ib_async) · BSD-2-Clause | Python-first async TWS/Gateway prototype if adopting a new engine is too invasive. | Check its [protocol compatibility matrix](https://github.com/ib-api-reloaded/ib_async#versions-and-branches). Do not start a new deployment on archived [ib_insync](https://github.com/erdewit/ib_insync). |
| [rust-ibapi](https://github.com/wboayue/rust-ibapi) · MIT / [IBind](https://github.com/Voyz/ibind) · Apache-2.0 | Alternative Rust TWS client / Python Client Portal Web API client. | Different interfaces and session requirements. Do not run competing writers on one account or rewrite in Rust without profiling. |
| [alpaca-py](https://github.com/alpacahq/alpaca-py) | Broker-maintained Python client for a separate US experiment. | Useful for paper API lifecycle tests; does not solve UK execution or prove fill quality. |

### Research, models and pattern libraries

| Project | Use or reject |
|---|---|
| [TA-Lib](https://github.com/TA-Lib/ta-lib) · BSD-3-Clause | Fast numerical reference. Its [harami implementation](https://github.com/TA-Lib/ta-lib/blob/main/src/ta_func/ta_CDLHARAMI.c) uses separate long/short averages and permits a matching endpoint in some cases. Compare against current strict nesting on labelled examples. A library output is a shape, not a win probability. |
| [arch](https://github.com/bashtage/arch) | GARCH baseline, stationary/block bootstrap and Superior Predictive Ability tests. Useful before adding neural networks. |
| [scikit-learn](https://github.com/scikit-learn/scikit-learn) and [LightGBM](https://github.com/microsoft/LightGBM) | Retain the existing stack for regularised baselines, probability calibration and small nonlinear challengers. Measure single-event latency, not just batch throughput. |
| [Qlib](https://github.com/microsoft/qlib) · MIT | Reference for pooled cross-sectional research and workflow design. Not a ready-made licensed UK dataset or a reason to replace the existing experiment registry. |
| [vectorbt](https://github.com/polakowo/vectorbt) | Useful for rapid parameter screens. Recheck shortlisted rules in event replay. [Apache 2.0 with Commons Clause](https://github.com/polakowo/vectorbt/blob/master/LICENSE.md) is source-available with restrictions, not plain Apache. |
| [Backtrader](https://github.com/mementum/backtrader) · GPL-3.0 / [backtesting.py](https://github.com/kernc/backtesting.py) · AGPL-3.0 | Readable bar-level controls. Neither OHLC engine can reconstruct unobserved queue position or intrabar ordering from four prices. Review licence obligations before integration. |
| [TLOB](https://github.com/LeonardoBerti00/TLOB) · MIT | Research model for a later depth-data study. Reproduce the paper label first; separately test executable labels, latency and cost. |
| [FinRL](https://github.com/AI4Finance-Foundation/FinRL) · MIT | Research only. An optimiser can exploit a simulator's impossible fills. Do not train an autonomous policy against the current bar engine. |
| [TradingAgents](https://github.com/TauricResearch/TradingAgents) | Use the analyst/debate pattern for offline hypothesis generation or post-trade review. Keep generated text, network calls and model-provider outages outside order authorisation. |
| [Freqtrade](https://github.com/freqtrade/freqtrade) / [Hummingbot](https://github.com/hummingbot/hummingbot) | Useful crypto architecture references; not UK cash-equity broker, calendar, auction or tax implementations. |

**Build versus buy:** keep the existing research UI, registry, cost scenarios and immutable forecasts. Pilot one execution engine in isolation. Reuse a supported broker adapter if it passes the tests below. Build the decision rules, instrument validation, risk limits, reconciliation and evaluation harness specific to this account. Do not run multiple frameworks in series. Verify the exact pinned release, licence, maintainer activity, dependency health and failure recovery before adoption. No third-party engine was connected to a broker in this study.

## 6. A testable trading policy

### Data and candidate events

The following is a **proposed experiment**, not an assertion of profitability. Fix the primary specification before testing. Start with point-in-time liquid SETS names determined using the **preceding** 20 sessions' median traded value and spread; include historical delistings and changes of membership. Re-run the original 10/20/50 lists for comparison only. Estimate thresholds on training periods only.

Use completed one-minute observations to build five-minute bars. Evaluate all eligible five-minute closes during continuous trading, not just one profitable hour. For ordinary full days, the broad SETS window is 08:00–16:30 London; use the [exchange trading guide](https://docs.londonstockexchange.com/sites/default/files/documents/mit201-guide-to-the-trading-system-15-8-20260119_0.pdf), calendar, early closes and actual phase messages. Exclude auctions, halts, uncertain reopenings and stale quotes. If holding 30 minutes intraday, leave 30 minutes plus a liquidation buffer before the close. A multi-session variant needs separate overnight gap, dividend and funding assumptions.

| Hypothesis | Exact causal trigger to test | What would disprove it |
|---|---|---|
| Breakout continuation | Close above the highest high of the **previous** 12 completed five-minute bars, not including the trigger bar. Compare volume with the same slot over prior sessions. Record distance above resistance in ticks and volatility units. | Gains vanish with the next executable ask, realistic delays or a spread filter; a time-matched momentum baseline works as well. |
| Failed breakdown / reversal | Low pierces prior support, close reclaims it, then test engulfing/harami as an additional flag. Prior support is the previous 12-bar low or previous session low, fixed before the trigger. | No incremental value over a simple reclaim or performance is concentrated in a handful of overnight rebounds. |
| Volatility contraction then expansion | Prior 30-minute realised variance below its historical same-slot lower quartile, followed by range expansion and a signed break. Compare with the same break without the contraction test. | Better movement forecasts fail to produce profitable direction after costs. |
| Order-flow timing | Only with an adequate event feed: accumulate signed changes at the best bid and offer, normalise by prior depth, lag to the decision time. Compare with top-size imbalance `(bid_size − ask_size)/(bid_size + ask_size)`. | Improvements disappear after data sampling, fill conditioning or measured broker latency. |

**Resistance is an input, not a drawing.** Track previous-session high/low, a completed opening range, rolling extrema and session VWAP calculated only from eligible trades already received. For a reversal, measure the distance to the nearest still-unbroken overhead level. Reject a proposed target that requires crossing it unless a separate breakout model validates that assumption. For a breakout, use the *next* higher level, not the level just crossed. If no level is known, encode “unknown”, not infinite upside. A swing high needing future bars becomes usable only when confirmed.

### From a pattern to a decision

1. **Forecast magnitude.** Let `RV(t,H) = Σ r²` over the next H minutes, using one-minute log midquote returns. Predict positive variance, not a signed return. Start with the same time-slot median, an exponentially weighted estimate and a regression on short, session and multi-session volatility. Add lagged market/sector volatility and time-of-day. Compare forecasts with QLIKE `log(v̂) + RV/v̂` for positive `v̂` (lower is better on the same sample).
2. **Forecast tradability.** Estimate probability of a fill by the entry deadline, conditional return if filled, and a downside quantile. Features include market-adjusted momentum, gap, volatility surprise, distance to support/resistance and VWAP, time-normalised volume, spread, depth, and candle flags. Compare logistic regression against shallow boosted trees; calibrate on a later, disjoint period. Do not compute VWAP or relative volume using the day's future total.
3. **Label the actual policy.** At the first quote available after decision and simulated latency, submit a virtual marketable limit with a predeclared price cap, size and expiry. Respect displayed size and partial fills. For the primary test, liquidate on the executable bid after 30 minutes or earlier on a predefined protective stop. Measure the result from actual simulated fills, net of explicit fees. Store no-fill, partial, stopped, timed exit and rejected separately. A missed fill is not a winning forecast.
4. **Select or abstain.** For each candidate order, estimate `EV per intent = Σ P(s | information at decision) × net GBP outcome(s)` over fill fractions, exits and no-fill scenarios. Include lost opportunity in execution analysis; do not book missed trades as realised losses. Require a positive conservative estimate after uncertainty, price movement and costs, with portfolio capacity available. Re-evaluate if the quote moves before handoff. If no candidate qualifies, hold cash.
5. **Manage the exit.** Compare the time stop against a separately fixed structure stop below support with an exit near resistance, and against v2.6's 7R rule. Keep entries identical for this comparison. A 7R target is a requested price, not an average payout. A stop-market may slip; a stop-limit may never fill. Model both risks, including gaps and halts ([stop-order mechanics](https://www.finra.org/investors/insights/stop-orders-factors-consider-during-volatile-markets)).

**Sizing rule for simulation:** calculate a cash risk budget from current equity and remaining portfolio loss capacity. Divide by stressed per-share loss including the stop gap and costs, cap by available cash after fees, concentration and displayed/traded liquidity, round down to the broker's valid increment and recompute all fees. Reject zero or invalid quantity. Do not automatically inherit the old 1.5% risk or 35% position cap. Correlated sector exposures and pending orders consume the same budget.

## 7. Speed engineering and local measurements

### What is slow today

[`poll_once`](../candle-lab/backend/app/runner.py#L380-L450) fetches symbol histories sequentially, upserts bars, loads stored history, then scans closed bars before discarding all but recent detections. [`detect_closed_patterns`](../candle-lab/backend/app/patterns.py#L90-L161) repeatedly performs pandas row lookups inside rolling calculations. The [A/B harness](../candle-lab/backend/scripts/ab_patterns_v2.py) repeatedly calls the [portfolio simulator](../candle-lab/backend/scripts/portfolio_20d.py#L66-L90), which detects the same patterns for each rule set. A faster predictor alone would not address these costs.

**Measured here:** one x86-64 cloud VM, CPython 3.12.3, pandas 2.2.3, NumPy 2.1.2, synthetic data, preconstructed frames, one warm-up per size, sequential calls. Only `detect_closed_patterns` was timed.

| Input for one symbol | Timed calls | Median | Observed min–max |
|---|---:|---:|---:|
| 540 rows, full scan | 7 | 1,145.64 ms | 1,117.07–1,166.13 ms |
| 13 rows, bounded scan | 100 | 17.36 ms | 17.13–23.22 ms |

**Ratio of medians: 66.0×** for the task of obtaining the latest result. The two calls deliberately produce different amounts of history. At all 528 eligible endpoints, latest-bar pattern, conditions and constituent timestamps matched, with **46 detections** after warm-up. This one seed does not prove equivalence for all patterns, edge cases or future detector versions. It excludes data acquisition, frame slicing, storage, model, risk, order routing and broker latency. No production speedup was implemented. The bounded call by itself still consumes most of the proposed local budget.

A second run of the snippet below reproduced **528 matches and 46 detections**, with medians of 1,148.84 ms and 16.54 ms. The same input checks repeatability, not performance on independent market data.

**Reproduce** from `candle-lab/backend` with repository-pinned pandas and NumPy:

```python
import time
import numpy as np
import pandas as pd
from app.patterns import detect_closed_patterns as detect

rng = np.random.default_rng(4733)
n = 540
o = 100 + rng.normal(0, .3, n).cumsum()
c = o + rng.normal(0, .4, n)
frame = pd.DataFrame(dict(
    bar_start=pd.date_range("2025-01-01", periods=n, freq="h", tz="UTC"),
    open=o, high=np.maximum(o, c) + .1, low=np.minimum(o, c) - .1,
    close=c, volume=rng.integers(1, 10000, n), closed=True,
))
def at(detections, i):
    return [(d.pattern, d.conditions, d.bar_starts)
            for d in detections if d.confirm_index == i]

reference = detect(frame)
for i in range(12, n):
    assert at(reference, i) == at(detect(frame.iloc[i-12:i+1]), 12)
print(n - 12, sum(d.confirm_index >= 12 for d in reference))
for length, repetitions in [(540, 7), (13, 100)]:
    x = frame.iloc[-length:]
    detect(x)
    ms = []
    for _ in range(repetitions):
        start = time.perf_counter_ns()
        detect(x)
        ms.append((time.perf_counter_ns() - start) / 1e6)
    print(length, np.percentile(ms, [0, 50, 100]))
```

### Proposed streaming architecture

```text
Licensed quotes, trades and market status
  → sequence, freshness, units and session checks → per-symbol rolling state
  → candidate and calibrated score → shared portfolio risk reservation
  → durable order intent → one broker writer → acknowledgements and fills
                                                ↓
    replay, reconciliation, monitoring ← append-only event journal

Separate research process: recorded events → training → locked evaluation
                         → human approval → versioned local model snapshot
```

- **Compute once.** Maintain ring buffers, rolling sums and monotonic high/low queues. Detect only newly closed bars. Process missed bars in order to restore state, not as fresh opportunities. Test exact parity on labelled boundary cases, corrections, warm-up, session transitions and restarts. The 13-row experiment covers only detector context, not VWAP, support history or open orders.
- **Research throughput.** Fetch one immutable maximal history per instrument. Cache features/detections by raw-data hash, adjustment policy, detector version, sampling and warm-up. Slice common sessions, reset portfolio state per trial and keep each cash book chronological. Parallelise independent trials, not conflicting updates to shared cash. Checkpoint each result with its config and input hashes. Compare ledgers against the original before accepting faster output.
- **Keep the execution path small.** Use a local, preloaded scorer. No LLM calls, remote feature store, dashboard requests, retraining or historical SQL scans per signal. Persist an order intent before sending; measure the write. Bound queues, prioritise fills, protection and cancels, and block new exposure on overload. Do not drop order events or silently skip book deltas.
- **Optimise only the measured bottleneck.** Start with arrays and incremental Python state; move a proven hot loop into compiled code if necessary. Benchmark the exact production model, thread count, concurrency, logging and persistence. Batch research; do not wait to batch time-sensitive orders.

### Latency contract to test, not a service guarantee

| Stage | Initial budget or measurement |
|---|---|
| Exchange/provider → local receipt | Measure event age with synchronised clocks, feed sampling, gaps and worst stale burst separately. Never infer this from local compute time. |
| Local receive, validate and dispatch | 2 ms budget |
| Incremental state, feature extraction and inference | 5 ms budget |
| Portfolio checks and durable reservation | 8 ms budget |
| Serialise and hand to broker adapter | 5 ms budget |
| Local receipt → adapter handoff | **Measure actual combined p99 ≤20 ms** under normal and burst load. Stage allocations are diagnostic; percentile sums are not a combined percentile. |
| Handoff → broker acknowledgement → first/full fill or cancel | Measure separately by order type, symbol, route, volatility and size. Count rejects, timeouts and unfilled orders. Acknowledgement is not execution. |

Use a monotonic clock for local durations, synchronised wall clocks for external comparisons and explicit clock-error bounds. Record decision quote, order ID, acknowledgement, every fill and subsequent prices. Report median, p95, p99, worst case, queue depth and missed deadlines on at least 100,000 replayed events, including a 5× burst and a simultaneous 50-symbol close. Do not label a short microbenchmark as production p99.

**Find the useful speed, not the fastest demo.** Replay at additional delays of 0, 50, 250, 500, 1,000 and 5,000 ms, then at empirically observed feed, order and cancellation delay distributions. Recalculate the price and available quantity at arrival. Plot net expectancy and fill rate against delay. If observed tail latency consumes the advantage, reject that horizon. An hourly candle, a sampled feed and a fast CPU are not interchangeable.

## 8. How to measure accuracy without fooling ourselves

### Pre-register the comparison

1. **Freeze the question.** Primary endpoint: paired difference in daily net GBP return on identical shared starting cash against the best simple eligible comparator selected on development data. Also require positive absolute returns net of fixed costs. Record instruments, dates, session rules, cost schedule, model versions, trade frequency objective, maximum drawdown and allowable losses before looking at test results.
2. **Use independent time periods.** Aim for at least three years of point-in-time quotes and trades spanning different volatility regimes. Example: reserve the newest six months untouched; on the earlier history roll 12 months training, two calibration/selection, one test, advancing one month. Split all stocks together by session. Remove training observations whose label, open position or execution window overlaps the next partition. Fit every transform and threshold using past data only. Also hold out symbols or sectors. If evidence is sparse, report insufficient evidence.
3. **Use defensible controls.** Cash/no trade, a passive exposure-matched benchmark including dividends, simple time-matched momentum, the corrected frozen v2.6 rules and each candidate without ML. For v2.6 keep original overnight rules separate from an intraday-flat variant. Include blocklist-on/off and leave-one-sector-out tests. Match exposure, costs, cash constraints and trading opportunities. Compare all books; do not treat them as independent observations.
4. **Ablate one change at a time.** Compare candle flags with no flags; add resistance distance; add volatility and relative volume; add spread/depth; change exit; only then change model. Track all trials including failures and abandoned runs. Use [White's Reality Check](https://doi.org/10.1111/1468-0262.00152) or a superior predictive ability test across candidate return series; use [Deflated Sharpe](https://doi.org/10.3905/jpm.2014.40.5.094) as a selection-bias diagnostic, not proof.
5. **Validate orders, not charts.** Replay in receipt order with venue status, ticks, fees, queue assumptions, cash reservations, corporate actions, partial fills and races. Use one cash pot; mark holdings to a liquidatable price. Compare normal and adverse assumptions: doubled spread/slippage, worse fill probability, measured tail latency, missed best trade, gap through stop, trading halt, data outage and rejected exit. Recompute fees rather than doubling taxes.
6. **Read the lockbox once.** Freeze the selected policy before the final test. If it fails, do not retune and reuse the same period as a new holdout. Collect fresh evidence. Keep the trial register, input hashes, fills, daily equity and rejection reasons even for failed experiments.

### Required scorecard

| Question | Report | Reject when |
|---|---|---|
| Does the detector recognise the intended pattern? | Precision/recall on independently labelled candles, boundary cases and no-future-data tests. Compare streaming and batch outputs at every timestamp. | Results change when future rows are appended, or decision paths disagree. |
| Does the stock move enough? | QLIKE, error by volatility decile and time slot, improvement versus seasonal/EWMA forecasts. | Gains come from one regime or vanish on unseen names. |
| Is direction useful? | Precision, recall, precision–recall curve, class balance, Brier score, log loss and reliability by probability bin. Show fraction traded, no-trade rate and independent sessions. | High accuracy comes from predicting “flat”, tiny coverage, or overconfident probabilities. |
| Can we execute? | Fill and partial-fill rates, realised spread, implementation shortfall against the decision quote, adverse price moves after fills, latency and reject rates. | The model wins at midpoint but loses at attainable prices, or paper/live-like replay cannot reconcile. |
| Is it profitable enough for its risk? | Daily net equity including idle days and fixed overhead, net bp per traded notional, expectancy per intent and fill, turnover, maximum drawdown and duration, worst day, expected shortfall, exposure, concentration and capacity. | Returns disappear under realistic stress, breach the predeclared loss budget or rely on one symbol or anomalous fill. |

For calibration, use a later period distinct from training ([scikit-learn guidance](https://scikit-learn.org/stable/modules/calibration.html)). For uncertainty, resample **blocks of whole market days across all stocks together**, preserving serial dependence and paired strategy differences. Test several block lengths. Report a 95% interval and effective sample size, not just a point estimate. As intuition, even 70 wins in 100 independent trials yield a roughly **60–78% Wilson interval**; clustered trades can be less informative still.

**Proposed promotion rule:** the locked test must show a positive lower 95% confidence bound for net returns and for the paired improvement over the frozen comparator, with multiple-testing controls on development, positive stressed expectancy, affordable fixed costs and no risk-limit breaches. If there are too few independent periods for credible intervals, the result is **inconclusive**, not a pass. Demand separate operational evidence before any live consideration.

## 9. Execution safety and release plan

### What “on my behalf” must mean

Only a pre-approved strategy may request a position. A separate deterministic component owns permission to trade. The agent cannot change its risk budget, promote a new model, transfer funds, enable leverage, or switch itself from paper to live. External prose, news and model output cannot issue orders. Use dedicated credentials with least privilege, separate paper/live accounts or configurations and an explicit account allowlist. Never put raw credentials or restricted feeds into model prompts, logs or Git.

**Order lifecycle:** `intent → risk reserved → sent → acknowledged → partially filled → filled / cancelled / rejected`. Allow fills before acknowledgement, late fills during cancellation and duplicate or out-of-order callbacks. An uncertain submission goes to **unknown**, not straight back to “send”. Persist a unique intent key, strategy version, broker client/order/permanent IDs and execution IDs. One writer owns orders. Deduplicate fills by execution ID, reconcile positions, working orders and cash after every disconnect or restart, and resume only on agreement. See IBKR [order status](https://www.interactivebrokers.com/docs/tws-api/doc/order-management/order-status), [executions](https://www.interactivebrokers.com/docs/tws-api/doc/order-management/execution-details) and [cancellation scope](https://www.interactivebrokers.com/docs/tws-api/doc/orders/cancel-order).

| Failure | Required behaviour |
|---|---|
| Stale feed, crossed or invalid quote, sequence gap, clock drift, unexpected auction | Block entries, retain valid protection, resynchronise from a known snapshot and alert. Never assume a stale price is executable. |
| Wrong contract, pence/pounds mismatch, invalid tick, implausible price or order size | Fail closed. Validate [stock contract](https://www.interactivebrokers.com/docs/tws-api/contracts/stocks), [price increments](https://www.interactivebrokers.com/docs/tws-api/doc/orders/minimum-price-increment) and [LSE quote units](https://www.interactivebrokers.com/support/faq/content/lse-quote-pence-gbp-pound-118722451) before sending. |
| Partial fill, rejected protective order, cancel/fill race | Protect confirmed quantity only, resize on fills, prevent accidental shorts. Test broker-held [brackets](https://www.interactivebrokers.com/docs/tws-api/doc/orders/place-order) and [OCA groups](https://www.interactivebrokers.com/docs/tws-api/order-types/one-cancels-all) per route. Escalate unprotected exposure immediately. |
| Daily realised + unrealised loss, drawdown, outstanding risk, concentration, message rate or rejection limit breached | Latch entry halt; cancel owned entry orders, preserve protective exits, alert operator. Require explicit reviewed reset. Reject operation if numeric limits are unset. |
| Process crash, uncertain acknowledgement, restart or broker outage | No blind retries. Reconcile with the broker, including late executions and manual positions. Use a separate operator control to halt trading; flatten only under a tested policy with confirmed positions and market availability. |

### Sequence and stop conditions

| Stage | Deliverable | Advance only if |
|---|---|---|
| 0. Feasibility | Written broker/data permissions, fee schedule, tax and contract map, annual budget | The account and economics permit this exact use. Otherwise stop or study a different market separately. |
| 1. Correct replay | Shared state machine, immutable data snapshot, event journal, cost/units and fill tests | Identical inputs give identical decisions; fees reconcile to pennies; no impossible fills, duplicate orders or look-ahead. |
| 2. Signal challenge | Frozen protocols, full trial register, walk-forward and locked scorecard | Statistical and economic gates in §8 pass. No obligation to select a winner. |
| 3. Shadow then broker paper | Record signals without orders, then paper orders, latency histograms, daily reconciliation and outage drills | Suggested operational minimum: 30 distinct sessions plus enough events to bound risk; zero unexplained position differences or duplicate orders. This is not a profitability threshold. |
| 4. Separate live decision | Human review of evidence, signed limits, emergency access, rollback drill and narrowly capped pilot proposal | Explicit new authorisation, permissions still valid, all previous gates passed. Paper fills alone never authorise capital. |

IBKR [paper trading limitations](https://www.interactivebrokers.com/support/faq/content/limitations-paper-trading-account-35807733) include simulated top-of-book fills and differences for stops and some order types. As a result, require adverse execution replay even when paper trading looks excellent. Do not use scheduled GitHub Actions as an intraday execution service: keep them for research, tests and reports.

## 10. Bottom line

The first investment should be **credible quotes, realistic costs and a repeatable simulator**, followed by incremental detection and a simple calibrated decision model. The strongest immediate speed result is avoiding unnecessary recomputation. The biggest accuracy risk is measuring the wrong thing: a correct midpoint prediction is not a profitable fill. If data rights, annual overhead or attainable prices make the strategy uneconomic, the correct result is to remain in paper mode.

**Scope of verification:** public documentation, academic research and selected GitHub code reviewed; repository artifacts recalculated and detector timing measured as described. No paid dataset acquired, no new predictive model trained, no new market-return backtest performed, no broker account connected and no orders submitted. Published fees and licences can change. The proposed targets and release gates are engineering recommendations, not guaranteed performance or personalised investment advice.
