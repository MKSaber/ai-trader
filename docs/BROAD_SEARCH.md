# Broadened trend search

**Decision: leave the paper deployment on 28-day momentum.** A wider
grid, chosen only on 2023–2024, ranked cross-sectional 28-day momentum
first. That winner was then scored on windows that had already been
opened. It lost more than the deployed rule on the later bear market, so
it was not promoted. This is paper research. No orders are sent.

## What was added

The earlier daily family is still in the grid. This pass also tried:

- momentum lookbacks from 5 to 112 days
- averages of 10, 30, 75 and 150 days
- Donchian channels of 10, 40 and 100 days
- faster dual averages, and a majority vote of 20-day momentum,
  28-day momentum and the 50-day average
- 28-day momentum confirmed by a 20, 50 or 100-day average
- half-size and 40% volatility-scaled versions of 28-day momentum
- holding only the strongest coin whose 28-day return is positive
- six-hour momentum using 28, 56 or 112 bars, built from the
  15-minute snapshot

Selection stayed 2023-01-01 to 2025-01-01. Buy-and-hold remained the
benchmark and was not eligible to win. The holdout and the later year
had already been inspected, so they were not used to choose.

```sh
cd backend
python -m app.agent.broad_search --daily /tmp/candle-1d --fifteen /tmp/candle-15m
```

## Selection ranking

Sterling uses 0.747 GBP per USDT. Buy-and-hold made +£40,542.97 on the
same selection years.

| Rule | Trades | Selection net |
|---|---:|---:|
| Strongest positive 28-day coin | 71 | +£27,275.64 |
| 28-day momentum, full sleeve | 83 | +£25,265.14 |
| 28-day momentum and 50-day average | 72 | +£20,650.24 |
| 10-day momentum | 155 | +£20,554.57 |
| 10/40 dual average | 32 | +£20,089.35 |
| 28-day momentum, volatility scaled | 83 | +£16,513.27 |
| 28-day momentum, half sleeve | 83 | +£9,072.61 |

Half size and volatility scaling reduced the selection profit. Six-hour
momentum with a 28-day lookback, 112 bars, made +£16,816.02 and did not
lead the daily rules.

## Already opened windows

These figures are diagnostic. They did not choose the rule.

| Window | Deployed 28-day rule | Cross-sectional winner |
|---|---:|---:|
| 2025-01-01 to 2025-09-19 | +£1,030.41 | +£3,710.78 |
| 2025-09-19 to 2026-12-19 | −£1,035.24 | −£2,366.26 |
| 2025-12-19 to 2026-12-19 | −£544.95 | −£1,284.68 |

The cross-sectional rule made more while the opened holdout was rising,
then lost more in the later decline. The paper worker therefore stays
on the rule that lost less in that decline.
