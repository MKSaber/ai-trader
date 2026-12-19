# A slower crypto mechanism than 15-minute candle trades

**Research date:** 19 December 2026. **Decision:** stop trying to make the
15-minute candle model smarter. The next paper experiment should be a frozen,
long-only trend rule on daily closes. That rule actually buys and sells the
coins. It is not yet a validated profit.

The [v3.1 replay](BINANCE_REPLAY.md) lost or abstained. Holding USDT for the
whole year was the idle benchmark, not the intended strategy. On spot, selling
a coin returns the book to USDT until the next buy. A trader who refuses every
exit is a buy-and-hold investor. In the diagnostic below, fully invested
buy-and-hold lost about **£1,830** on the same £5,000 from 19 December 2025
to 19 December 2026.

## What the public evidence supports

| Source | Mechanism | Cost finding | Use here |
|---|---|---|---|
| [Liu and Tsyvinski, RFS 2021](https://doi.org/10.1093/rfs/hhaa113) | Time-series momentum in BTC, ETH and XRP at daily and weekly horizons | The paper documents predictability, not a fee-adjusted retail fill | Candidate: stay long after an up week |
| [Detzel, Liu, Tsyvinski, Financial Management](https://doi.org/10.1111/fima.12310) | Price-to-moving-average rules on Bitcoin | Reported breakeven costs of about 1.38% to 6.85% one way, above ordinary exchange fees, on their sample | Candidate family, not a promise for 2026 |
| [Han, Kang and Ryu, 2023](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4675565) | Crypto time-series momentum with daily mark-to-market | 15 bp per trade; many published momentum books look better until liquidation and costs are included. Best cited case: 28-day lookback, 5-day hold, Sharpe 1.51 versus 0.84 for the market, mainly from smaller downside | Use daily marks and costs. Do not copy their in-sample best pair |
| [Shen, Urquhart and Wang, 2022](https://centaur.reading.ac.uk/100181/3/21Sep2021Bitcoin%20Intraday%20Time-Series%20Momentum.R2.pdf) | First half-hour predicts the last half-hour in Bitcoin | Unlevered breakeven costs of 3, 7 and 10 bp. Bitstamp's 25 bp fee already exceeded that | Do not build the next agent on intraday momentum |
| [Gurgul, Lessmann and Härdle, 2025](https://nva.sikt.no/registration/0199c3a8a116-a8c80e2d-4faf-48ff-89a6-27b38cfa69c0) | LSTM, TFT and Autoformer on Bitcoin, 10-second to hourly | Cost-adjusted edge versus buy-and-hold was visible in 2017–2020 and weakened afterwards | A larger network is not the missing piece |
| [Financial Innovation, December 2025](https://doi.org/10.1186/s40854-025-00866-w) | CUSUM bars, triple-barrier labels, deep learning on BTC and ETH ticks through June 2023 | Reports positive results after 0.10% costs on that sample | Interesting labeling method. The sample ends before our test year, and the model is heavier than the failure we measured |
| Funding-carry notes, 2026 | Long spot, short perpetual, collect funding | Level carry decayed; one cross-sectional study reports walk-forward Sharpe near 0.39 and a deep drawdown. This needs futures, which the current spot paper book does not trade | Out of scope for the next spot replay |

Freqtrade's [sample strategy](https://github.com/freqtrade/freqtrade/blob/develop/freqtrade/templates/sample_strategy.py)
is a 5-minute RSI example with a 10% stop. [FreqAI](https://www.freqtrade.io/en/stable/freqai/)
retrains on a sliding window. Neither repository publishes a verified
after-cost profit for our coins and dates. NautilusTrader and Hummingbot are
execution engines. They do not create an edge.

## Check on our own Binance snapshot

This is a research diagnostic, not the official 15-minute replay. Daily bars
are UTC aggregates of the same five-minute files. The signal uses only
completed daily closes. The fill is the next day's open. Each side pays the
same 10 bp commission, 5 bp half-spread and 5 bp slippage as the earlier
replay. Each coin may use its full one-third of the £5,000 while the rule is
long. Idle cash is USDT, translated at £0.747. Rules were frozen before the
run: buy-and-hold, prior-week return positive, 20-day and 65-day momentum,
and close above the 50-day or 200-day average.

| Rule | Year trades | Year net | Prior year, 19 Sep 2025 to 19 Sep 2026 |
|---|---:|---:|---:|
| Buy and hold | 3 | −£1,830 | −£1,307 |
| Prior week up | 105 | −£363 | −£689 |
| 20-day momentum | 54 | **+£65** | −£878 |
| 65-day momentum | 20 | −£273 | −£671 |
| Close above 50-day average | 27 | **+£224** | −£616 |
| Close above 200-day average | 3 | −£29 | £0, no entry |

The year that hurt the candle agent was a bear market: BTC, ETH and SOL fell
about 47%, 48% and 53% in the official replay. A rule that sold and later
bought again could lose less than buy-and-hold and still lose money. The
20-day and 50-day rules finished the test year slightly ahead and lost
heavily in the preceding year. That pair of results is not a strategy. It is
a reason to freeze one simple rule and test it on dates that were not used
to pick it.

The 200-day rule barely traded. That repeats the user's objection: a filter
that never buys is not a trading result.

## What to build next

1. Keep spot, BTC/ETH/SOL, Binance costs, fractional lots and the £5,000 book.
2. Decide once per completed UTC day. If the close is above the 50-day
   average, buy at the next open and hold the coin. If the close is back
   below that average, sell at the next open. Do not add a second model,
   a candle pattern, or a parameter search on the year already inspected.
3. Report trades, days in the coin, costs, net USDT, and the buy-and-hold
   result for the same days. A zero-trade year fails the test.
4. Judge the frozen rule on a window that was not used to choose it. The
   prior-year loss above already warns that one green year is not enough.
5. Use machine learning only after that baseline trades and survives costs.
   A weekly refit can then weight the same daily features. It should not
   replace the requirement to enter and exit.

Paper research only. No live orders.
