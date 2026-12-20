# Daily trend rules

**Decision: keep the 28-day momentum rule as an offline paper replay.**
It bought and sold BTC, ETH and SOL, finished the 2023–2024 selection
years in profit, and stayed positive on the unused holdout from
2025-01-01 to 2025-09-19. It then lost money from 2025-09-19 to
2026-12-19. That later window was already inspected in earlier replays,
so it did not choose the rule, and it is still a warning. The
[v3 forward worker](PAPER_AGENT.md) is unchanged. No live orders.

## Why this family

The [candle-window search](CANDLE_WINDOWS.md) selected a daily reclaim
rule that lost its holdout. Earlier notes had already found that
15-minute candles lost after costs, and that a 50-day average was
positive on one inspected year and negative on the year before it.
Published crypto results are stronger for slower time-series momentum
than for intraday patterns, and they shrink once costs and daily marks
are included. This pass therefore froze a small daily family before
looking at 2023–2024:

- close above the 20, 50, 100 or 200-day average
- 20, 28 or 65-day close-to-close return above zero
- Donchian breakout of 20 days with a 10-day exit, or 55 days with a
  20-day exit
- 50-day average above the 200-day average
- buy-and-hold, as a benchmark that cannot win selection

The 28-day lookback is the pair highlighted by Han, Kang and Ryu for
time-series momentum. Their 5-day holding period was not copied. Here
the book stays long while the 28-day return remains positive, and it
sells at the next open after that return turns non-positive.

## Protocol

Daily Binance candles run from 2022-01-01 to 2026-12-19 00:00 UTC, so
the 200-day rules have history before selection. There were no missing
days.

| File | SHA-256 |
|---|---|
| BTCUSDT.csv | `19080d7625a46cd828cafdf8a9fd82c3b8a5ade645a40214c9188138da2e4a1f` |
| ETHUSDT.csv | `be5d054ecf091f307458e3c4abb0208757d744e2e48cf5f6ce0daff43ea8eda1` |
| SOLUSDT.csv | `d85a8655ee4285293c7fd2e51d74eaa7991c9dbc4093e5d3fe4932f78d18f8b9` |

Each coin starts with one third of £5,000 at 0.747 GBP per USDT. While
the rule is long, that sleeve is fully invested, subject to Binance lot
precision and a 5 USDT minimum. A flat book holds USDT. Costs match the
earlier replay: 10 bp commission, 10 bp spread and 5 bp slippage per
side. The signal uses the completed UTC close. The fill is the next
open. There is no 3% halt: a daily trend can draw down more than that
and still be the rule under test. Drawdown is reported instead.

Selection is 2023-01-01 to 2025-01-01. A candidate needed at least
three closed trades. The winner is the highest selection net USDT.
The holdout, 2025-01-01 to 2025-09-19, was opened once for that winner.
Acceptance required a positive selection result and a positive holdout
with at least three trades. The candle search had already opened that
holdout for a different rule. This family had not been scored on it.

```sh
cd backend
python -m app.agent.trend_search --data /tmp/candle-1d --out /tmp/trend-search.json
python -m app.agent.trend_search --data /tmp/candle-1d --rule mom_28 \
  --start 2025-01-01T00:00Z --end 2025-09-19T00:00Z
```

## Results

Sterling figures use the fixed 0.747 rate.

| Rule | Selection trades | Selection net | Holdout net |
|---|---:|---:|---:|
| Buy and hold | 3 | +£40,542.97 | +£1,528.63 |
| 28-day momentum | 83 | +£25,265.14 | +£1,030.41 |
| 20-day momentum | 114 | +£18,202.38 | not opened |
| Close above 50-day average | 60 | +£16,632.42 | not opened |
| Close above 20-day average | 119 | +£15,113.65 | not opened |
| Close above 200-day average | 31 | +£9,495.01 | not opened |
| Donchian 20/10 | 37 | +£7,828.44 | not opened |
| Donchian 55/20 | 19 | +£7,504.77 | not opened |
| 65-day momentum | 62 | +£7,359.28 | not opened |
| 50-day average above 200-day | 10 | +£5,494.12 | not opened |
| Close above 100-day average | 61 | +£5,486.77 | not opened |

Every candidate made money in the 2023–2024 bull market. Buy-and-hold
made more. The 28-day rule won the selection among rules that trade.

| Window | Trades | Wins | Net USDT | Net GBP |
|---|---:|---:|---:|---:|
| Selection, 2023-01-01 to 2025-01-01 | 83 | 31 | +33,822.14 | +£25,265.14 |
| Holdout, 2025-01-01 to 2025-09-19 | 36 | 13 | +1,379.40 | +£1,030.41 |
| Later inspected dates, to 2026-12-19 | 58 | 18 | −1,385.86 | −£1,035.24 |

Holdout profit was uneven: BTC −221.86 USDT, ETH +1,352.93, SOL +248.33.
Selection profit was also concentrated in SOL, +26,704.76 USDT of the
+33,822.14 total. Win rates stayed low, 31/83 and 13/36, which is normal
for a trend rule that pays for many small exits with fewer large holds.
Selection drawdowns were about 37% on BTC, 46% on ETH and 43% on SOL.

On the later inspected dates every rule in the earlier diagnostic had
already seen the same bear market. The frozen 28-day rule lost
£1,035.24. Buy-and-hold lost £3,414.97 on the same daily bars. Losing
less than a falling market is not the same as a profitable year.

## What was implemented

`python -m app.agent.trend_search --rule mom_28` replays only this frozen
rule. The [paper worker](MOMENTUM_PAPER.md) runs it forward on public
prices. It does not replace the v3 worker, and it does not send orders.
