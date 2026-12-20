# Paper funding hedge and self-directed desk

**Status: paper only.** No API key, wallet or order endpoint. The
[28-day momentum worker](MOMENTUM_PAPER.md) keeps running. This note
adds two paper paths: a funding hedge, and a desk for your own spot
decisions.

## Hedge

Each coin buys spot and shorts the same USDT perpetual quantity. When
funding is positive, the short receives it. Quantity stays fixed after
entry, so the hedge stays coin-neutral while the notional moves with
price. The replay assumes the long spot can margin the short. It does
not model liquidation, borrow limits or a venue that refuses the short.

Spot costs match the daily replay: 10 bp commission, 10 bp spread and
5 bp slippage. The perpetual pays 5 bp fee and 5 bp slippage. Funding
cash is `quantity * spot open * rate` for prints in that UTC day. Fills
use the daily open. The book starts from £5,000 at 0.747 GBP per USDT,
split across BTC, ETH and SOL.

Two rules were frozen before the scores:

- **always**: hold the hedge for the whole window
- **gated**: hold only when the previous UTC day's mean funding was
  positive

Gated mode pays the entry and exit costs too often. Always-on is the
rule kept for the paper book.

## Data

Public archives from `data.binance.vision`, 2023-01-01 through
2026-11-30. `fapi.binance.com` returned HTTP 451 from this environment.
Spot files switch from millisecond stamps to microsecond stamps in
2025. The loader accepts both. Each coin has 1,430 aligned days and
4,290 funding prints, with no missing day.

| File | SHA-256 |
| --- | --- |
| BTCUSDT-funding.csv | `cad8e1d4bfc10a359299ed9be2df70e53ba0b1a7a70e0cf208bbb39667438415` |
| BTCUSDT-perp.csv | `0098a88ef2f592009fae80a4c05ce3cd334fb743c30533cb9fe6a1f85b80889d` |
| BTCUSDT-spot.csv | `492c5113b841e1b8ac00a50a30b95a68bcab22652ac9fbc2ed992103be8cb517` |
| ETHUSDT-funding.csv | `c7c378e7efa75aaa055b415ea5c10fea33ed0bab15d08832d7862be597680c7f` |
| ETHUSDT-perp.csv | `138d8296b272b519e2366cddf86e46ffff3dc4c82ace8a786473d7ab0c1f8a25` |
| ETHUSDT-spot.csv | `82c343e2d7ad988a7a647e1ec97c10458447e52687c95f7d02d03679e91316fe` |
| SOLUSDT-funding.csv | `da98c5d548c359342c294f8bce24bb2f440bd1c1749c5d09ad6c30240355ee98` |
| SOLUSDT-perp.csv | `35dd4fa114da9f5a97b45c43633258f013ce485807560197f54327ad3e5af604` |
| SOLUSDT-spot.csv | `ac8bace57348f25f017f4e75cf7b18eb1329388804a936d9d5210ccb2b8f8cf0` |

Replay:

```sh
python -m app.agent.funding_search --data /tmp/funding-carry
```

## Results

Each window opens a fresh £5,000 book. GBP uses the fixed research
rate.

| Window | Always-on | Gated |
| --- | ---: | ---: |
| 2023 | +£750.20 | −£200.77 |
| 2024 | +£943.79 | +£499.44 |
| 2025-01-01 to 2026-12-01 | +£223.05 | −£1,477.89 |

The later window was scored in the same pass as the earlier years. It
did not choose the rule. Always-on stayed positive there. SOL alone
finished that window at −0.83 USDT, because its funding sum was nearly
zero and the round-trip costs remained.

A single book opened on 2023-01-01 and held to 2026-12-01 finished at
+£7,009.56. That figure is larger because the 2023 SOL entry kept its
coin quantity while SOL rose. Peak SOL notional on that path was 26
times the starting sleeve. Inside 2023 alone the SOL hedge reached 12
times its sleeve. The window table is the fairer comparison for a new
£5,000 book. The continuous figure is not a promise that the same
profit repeats, and it depends on the short remaining open at the
larger notional.

## Forward paper hedge

```sh
python -m app.agent.funding_paper --state ../storage/artifacts/funding-paper.json --once
python -m app.agent.funding_paper --state ../storage/artifacts/funding-paper.json
python -m app.agent.funding_paper --state ../storage/artifacts/funding-paper.json --status
```

The worker reads public spot prices and public perpetual funding. The
first poll records the latest settled funding time and opens the hedge.
Later polls credit only newer funding prints. It does not place orders.

## Own decisions

```sh
python -m app.agent.desk --state ../storage/artifacts/paper-desk.json status
python -m app.agent.desk --state ../storage/artifacts/paper-desk.json buy --symbol BTC
python -m app.agent.desk --state ../storage/artifacts/paper-desk.json sell --symbol BTC
```

The desk uses the public last price. A buy spends at most one third of
peak equity. A 10% fall from the peak halts new buys. A halt still
allows a sale. This desk does not short and does not collect funding.
