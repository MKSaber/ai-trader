# Paper deployment of 28-day momentum

**Status: paper only.** This worker watches public Binance prices and
records simulated buys and sells for the frozen 28-day rule. It has no
API key, wallet or order endpoint. The [v3 worker](PAPER_AGENT.md) keeps
its own journal and is not replaced.

The rule is the best result that survived its original holdout. A later
[broadened search](BROAD_SEARCH.md) found a stronger 2023–2024 ranking,
and that ranking did not replace this deployment.

## Run

From `backend/`:

```sh
python -m app.agent.momentum_paper --state ../storage/artifacts/mom28-paper.json --once
python -m app.agent.momentum_paper --state ../storage/artifacts/mom28-paper.json
python -m app.agent.momentum_paper --state ../storage/artifacts/mom28-paper.json --status
```

Each coin starts with one third of £5,000 at 0.747 GBP per USDT. After a
UTC day closes, the worker compares that close with the close 28 days
earlier. A positive return buys the sleeve at the public last price. A
non-positive return sells it. The same closed day is acted on only once.
The state file is the paper book. Delete it only to start a new
experiment.

On 20 December 2026 the first poll left all three coins flat: the
28-day returns through the 19 December close were not positive.
