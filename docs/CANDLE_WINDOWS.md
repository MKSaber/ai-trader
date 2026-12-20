# Candle-window search

**Decision: do not promote a candle window.** The best selection window
made money on 2023–2024 and then lost on the unused 2025 holdout. The
[v3 paper worker](PAPER_AGENT.md) stays on its existing 15-minute defaults.
This search is paper research only. It places no orders.

## Protocol

The grid was fixed before the download. Selection used only
2023-01-01 00:00 UTC to 2025-01-01 00:00 UTC. The holdout,
2025-01-01 00:00 UTC to 2025-09-19 00:00 UTC, was opened once for the
selection winner. Dates from 2025-09-19 onward had already been inspected
in earlier replays, so they are reported and were not used to choose.

Each configuration changes four candle settings and nothing else:

- interval: 15, 60, 240 or 1,440 minutes
- lookback: 24, 48 or 96 bars
- support and resistance level window: 6, 12 or 24 bars
- holding horizon: 4, 8 or 16 bars

The setup is the existing long-only reclaim or volume breakout, with a
1.5 ATR stop and a target capped by prior resistance. Entries fill at the
next open. Costs are 10 bp commission, 10 bp spread and 5 bp slippage per
side. Each coin starts with one third of £5,000 converted at 0.747 GBP per
USDT. Position cap 25%, planned risk 0.5%, drawdown halt 3%.

A configuration needed at least 30 selection trades. The winner was the
highest selection net USDT, then more trades, then the shorter interval.
Acceptance required a positive selection result and a positive holdout
with at least 8 trades. A failed holdout was not retuned.

Fifteen-minute Binance candles from 2022-09-01 through 2026-12-19 00:00 UTC
were downloaded from `data-api.binance.vision`. Five missing bars on
2023-03-24 were stored as zero-volume flats at the previous close. Those
bars cannot fill an order. Coarser candles are sums of those 15-minute bars.

| File | SHA-256 | Gaps filled |
|---|---|---:|
| BTCUSDT.csv | `5ce0772dbf0e3ef4c847990d48c2377e5cc297aae5696ba9f4c35a34e604f9c9` | 5 |
| ETHUSDT.csv | `efe667e218d8712b4e06708edcce46ece1858cb88a56f08fdcf4b0639a4a5428` | 5 |
| SOLUSDT.csv | `fa8b550d63c08cebccf78bcafc23ea430eac733de3634a197d453f577da3c1b5` | 5 |

```sh
cd backend
python -m app.agent.window_search --data /tmp/candle-15m --download
python -m app.agent.window_search --data /tmp/candle-15m --out /tmp/candle-search.json
```

## Results

Sterling figures use the fixed 0.747 rate. They are trading P&L, not a
mark of idle USDT.

| Window | Trades | Wins | Net USDT | Net GBP |
|---|---:|---:|---:|---:|
| v3 baseline, 15m / 48 / 12 / 8, selection | 129 | 53 | −196.04 | −£146.44 |
| Best 60-minute row, 48 / 12 / 16, selection | 162 | 98 | +68.71 | +£51.32 |
| Winner, daily / 24 / 12 / 8, selection | 149 | 98 | +483.93 | +£361.49 |
| Same winner, 2023 only | 79 | 55 | +350.82 | +£262.06 |
| Same winner, 2024 only | 70 | 43 | +128.11 | +£95.70 |
| Same winner, holdout | 50 | 25 | −64.51 | −£48.19 |
| Same winner, later inspected dates | 45 | 18 | −187.42 | −£140.00 |

No 15-minute or 4-hour row finished the selection years in profit. All
three v3 baseline books hit the 3% halt during selection. The best
60-minute row also halted every coin. The daily winner did not halt in
2023 or 2024, and every coin was positive: BTC +120.26, ETH +140.90,
SOL +222.78 USDT.

The holdout reversed that. BTC still made +28.03 USDT. ETH lost 68.24 and
halted. SOL lost 24.30. Win rate fell from 98/149 to 25/50. On the later
inspected window every coin halted and the book lost 187.42 USDT.

The selection profit is also small beside fully invested buy-and-hold on
the same daily bars and costs: about +54,274 USDT in selection and +2,046
USDT in the holdout. The later inspected window's buy-and-hold lost about
4,572 USDT. The candle rule traded a fraction of each sleeve, so those
passive figures are context, not a matched benchmark.

## Why this is not a nominal strategy

The daily window was the best of the frozen grid on the selection years,
including both 2023 and 2024. It did not stay positive on the unused
holdout. Searching again after that holdout result would fit the test that
was supposed to stay closed. No paper default was changed, and no live
trading path was added.
