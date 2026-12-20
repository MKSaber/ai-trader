# Book jobs and mixes

**Decision: keep plain 28-day momentum.** The strongest-coin job won
2023 and then lost money in 2024. No mix was kept. No live orders.

## Plan

Each job uses the same £5,000 book, the same costs, and the same
windows. 2023 chose the candidate. 2024 had to beat plain 28-day
momentum. The window from 2025-01-01 to 2026-12-01 was scored after
that choice.

The jobs, frozen before the scores:

- `mom_28`: three equal sleeves, long while the 28-day return is
  positive
- `hedge`: long spot and short the perpetual on each sleeve
- `leader`: the whole book in the coin with the highest positive
  28-day return
- `cut`: `mom_28`, flattened after a 10% fall from the sleeve peak,
  and blocked until that momentum turns off
- `weekly`: `mom_28`, with the decision updated only on Sunday
- `pair`: long the strongest 28-day coin and short the weakest, half
  the book on each leg

Every pair of jobs was then mixed, with half the book in each job.

```sh
python -m app.agent.job_search --candles /tmp/candle-1d-long --funding /tmp/funding-carry
```

## Individual jobs

| Job | 2023 | 2024 | Later |
| --- | ---: | ---: | ---: |
| Strongest coin | +£29,638.41 | −£359.58 | −£393.28 |
| 28-day momentum | +£14,214.76 | +£2,009.79 | −£256.97 |
| Weekly momentum | +£9,470.77 | +£2,291.05 | +£1,344.73 |
| Peak-loss cut | +£3,204.85 | −£62.10 | −£387.95 |
| Long-short pair | +£2,505.35 | −£2,705.30 | −£300.61 |
| Funding hedge | +£750.20 | +£943.79 | +£223.05 |

The strongest-coin job put the whole book in one coin, so its 2023
profit came with a larger single-coin risk than the three-sleeve rule.

## Mixes

Fifteen mixes were scored. The best 2023 mix was momentum with the
strongest coin, at +£21,926.43. In 2024 that mix made +£824.97, behind
plain momentum. The momentum and hedge mix made +£7,482.35 in 2023,
+£1,476.66 in 2024, and −£16.94 later.

| Mix | 2023 | 2024 | Later |
| --- | ---: | ---: | ---: |
| Momentum and strongest coin | +£21,926.43 | +£824.97 | −£325.01 |
| Strongest coin and weekly | +£19,554.58 | +£965.67 | +£475.85 |
| Strongest coin and cut | +£16,421.50 | −£210.85 | −£390.48 |
| Strongest coin and pair | +£16,071.86 | −£1,532.45 | −£346.86 |
| Hedge and strongest coin | +£15,194.29 | +£292.09 | −£85.03 |
| Momentum and weekly | +£11,842.64 | +£2,150.24 | +£543.94 |
| Momentum and cut | +£8,709.57 | +£973.72 | −£322.39 |
| Momentum and pair | +£8,359.92 | −£347.88 | −£278.77 |
| Momentum and hedge | +£7,482.35 | +£1,476.66 | −£16.94 |
| Cut and weekly | +£6,337.71 | +£1,114.42 | +£478.47 |
| Weekly and pair | +£5,988.06 | −£207.18 | +£522.10 |
| Hedge and weekly | +£5,110.49 | +£1,617.37 | +£783.93 |
| Cut and pair | +£2,854.99 | −£1,383.70 | −£344.23 |
| Hedge and cut | +£1,977.42 | +£440.84 | −£82.41 |
| Hedge and pair | +£1,627.77 | −£880.76 | −£38.78 |

## What the later window showed

The later window did not choose the rule. Weekly momentum, and the
mixes that included it, were the books that stayed positive there.
Weekly momentum had already finished 2023 behind plain momentum, so
the frozen ranking did not select it. Using the later window now to
promote it would choose on dates that have already been inspected.
