# Further trend research

**Decision: keep 28-day momentum.** A trailing-stop variant beat it by a
few hundred USDT on 2023, 2024 and the unused 2022 year, then lost more
on the already inspected 2025–2026 window. That margin is too small to
replace the paper rule. No live orders.

## Why these rules

The deployed rule still lagged buy-and-hold in rising markets and lost
money in the later decline. This pass tested changes that published
crypto trend notes use for that failure mode: a nearby lookback, slower
rebalancing, a 200-day regime filter, an EMA crossover, a weekly clock,
an ATR trailing stop, a crash half-size overlay, inverse-volatility
weights, and a three-signal ensemble.

Daily Binance candles run from 2021-01-01 to 2026-12-19 00:00 UTC.

| File | SHA-256 |
|---|---|
| BTCUSDT.csv | `22fbe03074a30da1970f11a8203d7e8af724655b95667d0d6cbd5ef99acbf79a` |
| ETHUSDT.csv | `dd090fe6003a289454d208cb48995d061eb35d1e2a6c9e5d1cee3e7ce2f78184` |
| SOLUSDT.csv | `2aff702298059ce5e8a4bdef3b41c73d60f7bfcd2bd926c10a523586ca26f65e` |

## Protocol

2023 chose the candidate. 2024 had to beat 28-day momentum. 2022 had
not been scored before and was opened once after that confirmation.
2025–2026 had already been inspected, so it did not choose the rule.
Costs, lot sizes and the £5,000 book match the earlier daily replay.

```sh
cd backend
python -m app.agent.research_next --data /tmp/candle-1d-long
```

## 2023 ranking

| Rule | Trades | Wins | Net |
|---|---:|---:|---:|
| 28-day momentum with a 3 ATR trail | 44 | 18 | +£14,494.43 |
| 28-day momentum | 40 | 15 | +£14,214.76 |
| 30-day momentum, every third day | 20 | 11 | +£12,778.16 |
| 30-day momentum | 39 | 16 | +£12,537.17 |
| Three-signal ensemble | 39 | 14 | +£11,947.47 |
| Weekly 28-day momentum | 18 | 10 | +£9,470.77 |
| 28-day momentum and BTC above its 200-day average | 31 | 15 | +£9,333.29 |
| 28-day momentum above the coin's 200-day average | 29 | 14 | +£7,465.03 |
| Weekly inverse-volatility weights | 243 | 22 | +£7,459.52 |
| Crash half-size overlay | 40 | 15 | +£5,622.62 |
| 16/64 EMA crossover | 13 | 5 | +£4,499.12 |

## Confirmation

| Window | Trailing stop | 28-day momentum |
|---|---:|---:|
| 2024 | +£2,058.13 | +£2,009.79 |
| Unused 2022 | −£952.71 | −£956.90 |
| Already seen, 2025-01-01 to 2026-12-19 | −£334.70 | −£256.97 |

The trailing stop cleared the frozen comparison. It did not find a
different payoff. Both rules lost money in 2022, and the trail lost
more after 2025. The paper worker stays on plain 28-day momentum.
