# Signal singles and combinations

**Decision: keep plain 28-day momentum.** The dollar gate won 2023, then
made less than momentum in 2024. The frozen rule therefore kept the
paper worker unchanged. No live orders.

## Plan

Each candidate is 28-day momentum plus a veto. A veto can only flatten
the book. The close decides, and the next open fills. Costs, lots and
the £5,000 book match the daily replay.

The grid was frozen before the scores:

- the baseline, with no veto
- each single gate below
- every pair of those gates
- the mix of all nine gates

2023 chose the candidate. 2024 had to beat plain momentum. The later
window from 2025-01-01 to 2026-12-01 was reported after that choice.
News and liquidations were left out. There was no causal news archive,
and the public liquidation file returned HTTP 404.

| Gate | Flatten when |
| --- | --- |
| hk | Hang Seng last session fell more than 2% |
| cn | Shanghai Composite last session fell more than 2% |
| fed | the UTC decision day is an FOMC statement day |
| fund | that coin's mean funding that UTC day is above 0.05% |
| basis | the perpetual close is more than 0.20% above spot |
| oi | open interest rose more than 8% from the prior day |
| vol | 20-day realised volatility is above 80% |
| dxy | the dollar index rose more than 1% over 5 sessions |
| yld | the US 10-year yield rose more than 0.10 over 5 sessions |

CSI 300 history was unavailable from the public chart feed, so the
China gate uses the Shanghai Composite. Hang Seng, Shanghai, the dollar
index and the 10-year yield come from public daily charts. Funding,
spot and perpetual closes are the earlier Binance archives. Open
interest is the last Binance metrics print of each UTC day, from
2022-12-01 through 2026-11-30.

| File | SHA-256 |
| --- | --- |
| hsi.csv | `a09f3cf7efab2a19a2068353ea56037a0ba4adb2ee7716611faefc66fca8a49f` |
| shanghai.csv | `0b8f9fbd46d566354034bd338e6703598896bfa79410b32d1c9f573412267a83` |
| dxy.csv | `5754f7fd83e101a26b34a2552a012c9f64f123f7d1c9068ca29d759f7922eb4c` |
| tnx.csv | `fd765f8b5c31d3c180fad33a6d240cce6f59d6386da1736636891b5c94cdac7c` |
| BTCUSDT-oi.csv | `e58c7786555f1642b943095844ff53e32638f39a9c89c2650d0c9c0bb8203a52` |
| ETHUSDT-oi.csv | `041ff476a95b2a83f6ac5a2ff7a1294f5bc1cb897f696a5def3b6617eff9584b` |
| SOLUSDT-oi.csv | `8e98fb8d42ee63ed183a2c055658dbd3c2847f5ac745e3eb262533cde5d822eb` |

```sh
python -m app.agent.signal_search --candles /tmp/candle-1d-long --funding /tmp/funding-carry --signals /tmp/signal-combo
```

## 2023 singles

| Rule | Net | Trades |
| --- | ---: | ---: |
| Dollar gate | +£14,822.56 | 49 |
| 28-day momentum | +£14,214.76 | 40 |
| Shanghai gate | +£14,214.76 | 40 |
| Basis gate | +£14,214.76 | 40 |
| Fed-day gate | +£13,872.90 | 55 |
| Funding gate | +£13,619.01 | 41 |
| Yield gate | +£12,243.15 | 48 |
| Open-interest gate | +£10,309.21 | 65 |
| Hang Seng gate | +£8,969.39 | 68 |
| Volatility gate | +£4,449.33 | 40 |

On 2023 days when momentum wanted to be long, the Shanghai gate and the
basis gate never fired. The volatility gate rarely fired on Bitcoin or
Ether and often fired on Solana.

## Combinations

Forty-seven candidates were scored. Three mixes beat plain momentum in
2023, and each of them contained the dollar gate. `cn+dxy` and
`basis+dxy` matched the dollar gate alone, because those two gates did
not fire. `fed+dxy` made +£14,524.12. The full nine-gate mix did not
win. The Hang Seng, Fed and funding mix made +£8,295.19.

## Confirmation

| Window | Dollar gate | 28-day momentum |
| --- | ---: | ---: |
| 2023 | +£14,822.56 | +£14,214.76 |
| 2024 | +£1,363.04 | +£2,009.79 |
| 2025-01-01 to 2026-12-01 | −£854.20 | −£256.97 |

The dollar gate failed the 2024 check, so it was not kept. The later
window did not choose the rule. The Fed-day gate made +£2,333.62 in
2024, ahead of momentum, but it had already lost the 2023 ranking and
it lost more in the later window.
