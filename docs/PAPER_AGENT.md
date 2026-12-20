# V3 | GBP paper agent

**Status: research only. Neither model demonstrated an advantage over cash.**
This is a separate Python worker, not an update to Candle Lab's v2.6 rules
or the daily pipeline. It uses public market data and a local SQLite event
journal. There is no exchange login, private endpoint, wallet, live order
mode, short selling, leverage or automatic model promotion.

For the separate offline challenger, see the [v3.1 Binance replay](BINANCE_REPLAY.md).
It does not change the forward worker or its saved policy.
The [candle-window search](CANDLE_WINDOWS.md) also leaves those defaults unchanged.
The [daily momentum replay](TREND_RULES.md) is a separate offline paper path.
The [paper momentum worker](MOMENTUM_PAPER.md) runs that frozen rule forward.
The [broadened search](BROAD_SEARCH.md) did not replace it.
The [further research](FURTHER_RESEARCH.md) also left that rule in place.
The [signal combinations](SIGNAL_COMBOS.md) also left that rule in place.

## Run and inspect

From the repository root, run the optional Compose profile. It has no
Postgres, Redis, browser or credential dependency. The named `paperdata`
volume preserves history across container replacement.

```sh
docker compose --profile paper up -d --build paper-agent
docker compose logs --tail 12 paper-agent
docker compose exec paper-agent python -m app.agent status --journal /data/paper.sqlite
docker compose --profile paper stop paper-agent
```

Alternatively, use Python 3.12 in an isolated environment from `backend/`:

```sh
pip install -e ".[dev]"
python -m app.agent watch --journal ../storage/artifacts/v3-paper.sqlite
# From a second shell in the same directory and environment:
python -m app.agent status --journal ../storage/artifacts/v3-paper.sqlite
```

Use one worker per journal. `--symbols BTC ETH` restricts either command.
Each pair has **its own £20,000 simulation**, not a claim that three
positions can draw on the same £20,000. `status` shows the latest recorded
event, not a heartbeat. Check the worker's console for `idle` and errors.
Timestamps are Unix seconds. Stop a native worker with Ctrl+C; nothing
manages positions during downtime. Resume with the same command and file.
Restarting never backfills a missed trade. Use a new file when changing
parameters, code versions or starting another experiment. Never reset a
halted account to omit its losses from evaluation.

### Replay and compare

The following commands use only public GETs. The rolling Kraken endpoint
does not provide long-term history. A single invocation fetches **one**
snapshot and shares it across all requested fees and models.

```sh
python -m app.agent replay --symbol BTC
python -m app.agent replay --symbol ETH --compare-fees 80 20 120
printf '%s\n' '{"interval":60}' > /tmp/paper-hourly.json
python -m app.agent --policy /tmp/paper-hourly.json replay --symbol SOL --compare-fees 80 20 120
```

`--policy` precedes the command. For all supported keys and bounds see
[Policy](../backend/app/agent/domain.py). The sensitivity grid overrides
only the per-side commission in each result, never the running policy.
Rates are assumptions, not a quote for an account; check [current
fees](https://www.kraken.com/gb/pro/fees). One basis point (bp) is 0.01%.

Offline example using the repository's synthetic stock data:

```sh
printf '%s\n' '{"asset":"equity","interval":5,"commission_bps":5,"purchase_tax_bps":50}' > /tmp/paper-equity.json
python -m app.agent --policy /tmp/paper-equity.json replay --symbol VOD.L \
  --csv sample_data/synthetic_intraday_5m.csv --warmup 50
```

This short fixture demonstrates ingestion and abstention, not model quality.
CSV input requires `symbol,timestamp,open,high,low,close,volume,currency`.
Supply **closed**, time-aligned, chronological bars with timezone-aware ISO
starts, GBP or GBX and explicit volumes. `--csv` never contacts Kraken.
For stocks, specify `asset: equity`, cost assumptions and 5- or 15-minute
bars from ordinary 08:00–16:30 Europe/London sessions. The caller must
exclude half days, auctions, bad adjustments and unsupported instruments.
This simplified proportional fee model does not cover broker minima, PTM,
FX or special tax cases. The passive reference can hold across sessions;
it is not matched intraday risk. Do not benchmark v2.6 against these figures
without matching inputs, allocation rules and fees.

## Responsibilities and extension points

Source: [`backend/app/agent/`](../backend/app/agent). Dependencies point
from orchestration to the strategy and ledger, not back to the exchange.

| Module | Purpose | To change |
|---|---|---|
| `domain` | Immutable validated records and `Scorer` protocol | Policy limits, pricing and state contracts |
| `feeds` | Read-only [Kraken](https://docs.kraken.com/api/docs/rest-api/get-ohlc-data/) candles, top quote and local CSV | Map a new venue to `Bar` and `Quote`; never infer live orders from a file |
| `signals` | Series checks and bounded, backward-looking price features | Patterns and market context |
| `model` | Forward labels for training only; seeded Extra Trees | Feature/label pairing and prediction adapter |
| `experiment` | Replay-only standardised ridge and logistic challenger and fee grid | Add a `Trainer` returning a `Scorer` or `None` |
| `strategy` | Deterministic eligibility and expected net return threshold | When to request or decline a trade |
| `execution` | Cash, costs, sizing, protection, drawdown and bar exit ordering | Fill and risk assumptions |
| `replay` | Chronological comparison and evaluation | Refit cadence, controls and metrics |
| `forward` | Sampled bid/ask transitions | Freshness, spread and top-level size filters |
| `journal` | Append-only event and account checkpoints | Local storage and conflict handling |
| `monitor`, `__main__` | Data retrieval, scheduling and CLI composition | Operations, not trading logic |

### Trading rules

1. Ignore the forming bar. Reject invalid geometry, gaps or duplicate
   timestamps. A zero-volume interval is not a fill opportunity.
2. Look for either a low below the prior 12-bar floor followed by a close
   above it, or a close above the prior 12-bar high on at least 1.5× the
   prior 20-bar average volume. The last 48 completed bars supply context.
   Engulfing, harami and hammer flags are inputs, not instructions.
   Other inputs include returns over four horizons, volatility, relative
   volume, distance to levels and a volume-weighted close proxy, not tick VWAP.
3. Set protection 1.5 prior average true ranges below the signal close.
   Cap upside at the nearer of three ranges above or a confirmed historical
   swing high overhead. Reject a target that cannot cover costs, including
   after a gap. The fixed rule control skips only the learned filter.
4. Fit on past hypothetical next-open buys with resolved exits, including
   bars outside the trigger set to improve sample size. Require at least
   100 usable labels. The alternative linear classifier also requires both
   outcomes. No fit means no ML trade. Require predicted **net** return
   above 10 bp. Profit frequencies are uncalibrated diagnostics.
5. Size using the smallest of the cash cap (25%), planned stop risk (0.5%
   including costs) and available ask size when known. Use whole shares for
   equities. Model per-side commission, purchase tax, slippage and half
   spread on bar fills. Quoted fills already include spread. Monetary
   calculations use floating point for simulation, not settlement.
6. Exit on stop, target, eight-bar timeout or drawdown halt. The 3% peak
   drawdown threshold latches, blocking further entries. Loss limits are
   **not** guarantees: gaps, illiquidity and sampling can increase losses.

### What differs between replay and monitoring

Replay refits every 96 bars on at most 720 observed bars. Labels spanning
the train/test boundary are excluded. `--warmup 360` means bar index 360 is
the first decision. No entry is permitted without a full remaining holding
window. A next-open simulation is an optimistic latency assumption, not an
observed quote. Evaluate the entry bar too. A gap through a stop fills at
the worse open; a double touch with unknown ordering counts as a stop.
Exit timestamps are bar ends. A position without an executable last print
is not silently written off. Unresolved final positions fail the run.
Win rate is null without trades. Brier score is the mean squared probability
error on resolvable forecasts, including declined ones, not a trade hit rate.

The monitor checks approximately every 30 seconds, plus network and
processing time. While flat it fetches candles once per new interval,
refitting on a candidate using the latest closed history. It skips entries
over 120 seconds late. For approved entries it requests a fresh public book,
rejecting crossed quotes, HTTP snapshots older than 10 seconds, spreads above
30 bp and severe top-level sell imbalance (below −0.8). The server date
measures snapshot age, not the age of individual orders. Existing positions
are managed directly from sampled bids even without a new model. If bid size
cannot cover the sale, the exit stays pending until a sufficiently large bid.
The journal saves state and cause together with a unique per-pair sequence.
No quotes means no fills; network errors are logged, not backfilled.

This is **not tick replay**. Monitoring can miss intervening prices. The
historical results do not validate the additional quote filters or sampled
exits. There is no simulation of queue position, depth beyond the best
level, market impact, portfolio correlations or counterparty failures.

## Measurements, 19 December 2026

Public Kraken snapshots, 720 closed bars each; all times London (GMT).
15-minute evaluation: 16 December 05:00 to 19 December 22:45. Hourly:
4 December 23:00 to 19 December 22:00. The periods overlap. The data roll
forward; later API runs will not reproduce the same prices. Results below
use 80 bp per side, 10 bp spread and 5 bp slippage per side. Each row is a
separate account. Passive means buying at the first test open with the same
25% cash cap, then selling at the final close.

| Pair | Interval | Rules: trades / net | Trees: net | Linear: net | Passive: net |
|---|---:|---:|---:|---:|---:|
| BTC/GBP | 15 min | 0 / £0 | £0 | £0 | +£152.80 |
| ETH/GBP | 15 min | 1 / −£53.81 | £0 | £0 | +£461.32 |
| SOL/GBP | 15 min | 1 / −£100.00 | £0 | £0 | +£285.71 |
| BTC/GBP | 60 min | 10 / −£560.70 | £0 | £0 | +£112.67 |
| ETH/GBP | 60 min | 10 / −£462.13 | £0 | £0 | +£529.93 |
| SOL/GBP | 60 min | 9 / −£533.09 | £0 | £0 | +£280.31 |

Both models abstained at 80 and 120 bp. At **20 bp** the linear challenger
took one ETH/GBP 15-minute trade (−£14.18); trees stayed flat. Fixed rules
lost money on all six 20 bp runs. These 18 scenarios are neither independent
trials nor a model-selection holdout. **Zero trades means no measured
trading accuracy**, not a perfect success rate. There is no justification
here for deploying capital. Collect longer, separately licensed history
and forward quotes, and reserve untouched dates before revisiting selection.

One local Python 3.12 CPU measurement: 500 sequential BTC feature-and-tree
predictions on an already fitted model, median 1.12 ms, observed p99
1.75 ms; a single 720-bar fit took 64.5 ms. This excludes network, polling,
storage and execution. It is not a latency guarantee.

## Verification

From `backend/`, using the pinned development dependencies:

```sh
ruff format --check app/agent tests/agent
ruff check --extend-select ANN001,ANN002,ANN003,ANN2,C901 \
  --config 'lint.mccabe.max-complexity=7' app/agent tests/agent
pytest -q
```

CI runs these scoped style, annotation and McCabe checks and the full
backend suite. The initial measurement across 55 production functions
was mean 2.95, maximum 7 (`bar_exit` and `replay`). To inspect every score,
set the Ruff threshold to 0 locally; this intentionally returns nonzero.
The [agent tests](../backend/tests/agent) include a planted trend, flat
market, sudden gap, changed future history, fee stress and mock public API
with a worker restart. No network or exchange account is required in CI.
Synthetic profits validate mechanics only.
