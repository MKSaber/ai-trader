# v3.1 Binance spot replay

**Decision: keep this offline.** The challenger avoided losses by not entering
the market. It did not demonstrate profitable trading or measurable trade
accuracy. The sterling gains below are entirely from holding USDT. The
[v3 paper worker](PAPER_AGENT.md) remains unchanged.

## Results

Each run starts with **£5,000 total**, split equally between BTC/USDT,
ETH/USDT and SOL/USDT. Unused funds stay in USDT. Trading P&L is after
costs, translated at the **opening** FX rate. The final column uses the
**closing** rate to value all assets, including idle USDT.

| Independent run | v3 wins/trades | v3 trading P&L | v3.1 trades | v3.1 trading P&L | v3.1 ending GBP |
|---|---:|---:|---:|---:|---:|
| Original quarter | 10/26 | −£41.22 (−0.82%) | 0 | £0 (0%) | £5,240.33 (+4.81%) |
| Trailing year | 27/62 | −£59.26 (−1.19%) | 0 | £0 (0%) | £5,239.63 (+4.79%) |
| First nine months | 20/50 | −£58.20 (−1.16%) | 0 | £0 (0%) | £4,999.33 (−0.01%) |
| Prior year, excluding the quarter | 27/67 | −£72.62 (−1.45%) | 0 | £0 (0%) | £5,030.31 (+0.61%) |

The trailing year contains the quarter that motivated the changes. The
first nine months exclude it. The prior year is 19 September 2025 to
19 September 2026. All runs reset cash, fit schedules and risk
halts at the start; they are not additive or independent statistical trials.
The full-year v3 SOL account hit its 3% drawdown stop during the first nine
months, whereas the separate quarter started with a fresh risk budget.

| Asset | Quarter market move | Quarter v3 net | Year market move | Year v3 gross | Year v3 costs | Year v3 net |
|---|---:|---:|---:|---:|---:|---:|
| BTC | −41.84% | −£0.17 | −46.61% | +£26.27 | £31.47 | −£5.19 |
| ETH | −40.55% | −£2.78 | −47.71% | +£29.04 | £32.67 | −£3.63 |
| SOL | −45.55% | −£38.27 | −52.55% | −£13.98 | £36.46 | −£50.44 |

Market moves are raw USDT open-to-close returns. Totals use unrounded
ledger entries. All three v3.1 allocations earned zero trading P&L in every
window. Buying and holding 25% of each allocation with the same costs
lost £535.74 for the quarter, £614.46 for the year, £142.38 for the first
nine months and £522.00 for the prior year. This passive control has no
drawdown stop and is not risk matched.

### Why did this happen?

- **Costs exceeded v3's price gains.** The quarter made £1.53 gross and
  incurred £42.76 costs. The year made £41.34 gross and incurred £100.60
  costs. SOL alone lost £50.44 net over the year. Including currency changes,
  v3 ended at £5,197.12 and £5,177.52 respectively, £43.20 and £62.10
  below holding USDT. The first nine months lost £58.20 net after £22.44
  gross and £80.63 costs. The prior year lost £72.62 after £36.54 gross and
  £109.15 costs. Costs here measure friction on actual fills, not a
  simulation of how decisions would change with zero fees.
- **Too few comparable examples.** Of 239 quarterly signals passing the
  initial setup, cost, regime and confirmation checks, 229 had insufficient
  fitting/calibration data; the remaining 10 were in a paused SOL model.
  Over the year, 1,218 of 1,363 lacked support, 132 were paused, nine
  ranked below the cutoff and four failed the net edge floor. Only two
  of 159 coin-level refits enabled entries: ETH from 19 December 2025
  23:00 GMT and SOL from 5 September 2026 00:00 BST. Neither week produced
  a filled trade. No trades means the win rate is undefined. Forecast
  scores on hypothetical signals are not fill accuracy.
- **A wider training set still refused to trade.** The same entry rules
  were kept, but labels used every executable setup, including unconfirmed
  ones. Fit counts then exceeded 100 and calibration counts exceeded 48.
  Every weekly refit still paused the coin because the held-out top-quartile
  mean net return was nonpositive. That control also made zero trades in
  all four windows.
- **Removing learned filters did not help.** A diagnostic retaining the
  regime, confirmation, resistance and trailing rules but bypassing the ML
  gates won 14/73 trades over the quarter (−£147.52) and 26/90 over the
  year (−£151.01). All three accounts halted in each run. Annual gross P&L
  was −£3.65 even before £147.36 costs. Those 90 yearly confirmed trades
  all occurred in the first nine months; the later quarter added none
  because the halted books stayed closed. The independently restarted
  quarter diagnostic still lost £147.52. This is a separate chronological
  account, not a sum of overlapping hypothetical trades.

## What changed

1. On a closed 15-minute support reclaim or volume breakout, keep the v3
   resistance-capped target. Reject simultaneous nonpositive four-hour and
   24-hour returns. Require a positive final five-minute candle and positive
   rolling one-hour close-to-close return. No unfinished hourly candle is
   used.
2. Fit one 64-tree model per coin weekly on 90 days of executable confirmed
   setups; calibrate win probability by logistic regression on the following
   28 days. Purge eight bars at both boundaries so no label reaches across
   a split. Require 100 training and 48 calibration outcomes, with both
   classes in each. v3 already trained separately by coin; v3.1 also
   calibrates and pauses each coin independently.
3. Rank by raw predicted net basis points. Pause a coin if the realised
   mean net return of its calibration sample's top quartile is nonpositive.
   Require a current top-quartile score. Penalise any excess of raw over
   calibrated win probability by the bracket width in basis points. The
   adjusted expected edge must exceed 10 bp. No redistribution or shorts.
4. Enter at the next open. After a close at least one initial stop distance
   above entry, trail by that distance from the close, effective next bar.
   Never loosen protection. Gaps through stops fill at the open; ambiguous
   touches use the stop first. Exit after eight bars at most. Training labels
   share this stop logic; account drawdown and sizing remain portfolio rules.

The original v3 comparison uses its 720-bar history and daily fits. The
challenger uses 11,440 prior bars including a day of feature history and
two embargoes. All accounts use a 25% position cap, 0.5% planned risk and
3% per-coin drawdown halt. A halt is not a guaranteed loss cap.
Fractional quantities round down to 5/4/3 decimals for BTC/ETH/SOL with
a 5 USDT minimum purchase. Each side assumes 10 bp commission, 5 bp
half-spread and 5 bp slippage. No tax, FX conversion costs, funding,
interest, depth, latency or stablecoin failure simulation. The Binance
filters and fees are assumptions held fixed across history.

## Reproduction

From `backend/` with the pinned Python 3.12 environment. The download uses
[public Binance spot candles](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md#klinecandlestick-data)
and requires no key. Each snapshot contains 172,212 contiguous five-minute
bars. Aggregated prices matched all 9,460 independently downloaded v3
quarter bars per coin including warm-up. Volume differences were below
0.000000001 units. The quarter contains 8,740 evaluation bars, the year
35,040 per pair. The benchmark itself runs offline.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
data=/tmp/binance-replay
python -m app.agent.binance --data "$data" \
  --start 2025-05-01T01:00+01:00 --end 2026-12-19T23:00+00:00
run() {
  python -m app.agent.benchmark --data "$data" --cash 5000 \
    --start "$2" --end "$3" --opening-fx "$4" --closing-fx "$5" > "$1.json"
}
sep25=2025-09-19T23:00+01:00
dec25=2025-12-19T23:00+00:00
sep26=2026-09-19T23:00+01:00
dec26=2026-12-19T23:00+00:00
run quarter "$sep26" "$dec26" .7469 .7828
run year "$dec25" "$dec26" .7470 .7828
run nine "$dec25" "$sep26" .7470 .7469
run prior "$sep25" "$sep26" .7424 .7469
```

All boundaries are London local time (BST in May/September, GMT in
December), end exclusive. The FX proxy is the final [Kraken USDT/GBP
print](https://docs.kraken.com/api/docs/rest-api/get-recent-trades/) before
each boundary, breaking timestamp ties by trade ID: 17151854, 17598677,
18582557 and 19008664 in chronological order. These are not executable
Binance FX quotes. Ending GBP = (5,000 / opening FX + net USDT) × closing FX.
Reports include USDT trade ledgers, rejection counts, fit sizes and
individual drawdowns. Source CSV SHA-256 digests in BTC, ETH, SOL order:

```text
0c9f6ae937dd79d78d2a56df576df664ea39eab631976fdd05ffc98c329b2f6b
97b43e8c7e6628a02b5e1e977c4e1335bcffab7109b2f74120fbad78af474b70
75029d7ff17dd9d55209dcedf9e5862433f5d7d4615cbdb9ecc585ebf5537e1d
```
