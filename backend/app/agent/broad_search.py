"""Broader daily and six-hour search. Selection dates only choose a rule."""

import argparse
import json
from math import sqrt
from pathlib import Path
from statistics import pstdev

from app.agent.binance import LOT_PRECISION
from app.agent.candles import rollup
from app.agent.domain import Bar
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.trend import DAY, RULES, Rule, policy, replay_rule
from app.agent.trend_search import load_daily, score
from app.agent.window_search import load_csv

SELECT_START = 1_672_531_200
SELECT_END = 1_735_689_600
SIX_HOURS = 21_600


def candidates() -> list[Rule]:
    """Return the broadened grid frozen before this run."""
    rules = [rule for rule in RULES if rule.name != "buy_hold"]
    rules.extend(Rule(f"mom_{n}", "mom", n) for n in (5, 7, 10, 14, 21, 35))
    rules.extend(Rule(f"mom_{n}", "mom", n) for n in (42, 56, 70, 84, 112))
    rules.extend(Rule(f"sma_{n}", "sma", n) for n in (10, 30, 75, 150))
    rules.extend(
        Rule(f"donchian_{n}", "donchian", n, n // 2) for n in (10, 40, 100)
    )
    rules.extend(
        (
            Rule("dual_10_40", "dual", 10, 40),
            Rule("dual_20_50", "dual", 20, 50),
            Rule("dual_20_100", "dual", 20, 100),
            Rule("vote", "vote", 50),
        )
    )
    for lookback in (14, 28, 56):
        for average in (20, 50, 100):
            rules.append(
                Rule(
                    f"mom_{lookback}_sma_{average}",
                    "confirm",
                    lookback,
                    average,
                )
            )
    return rules


def _rank(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda row: row["net_usdt"], reverse=True)


def _vol(bars: list[Bar], index: int) -> float:
    returns = [
        bars[i].close / bars[i - 1].close - 1
        for i in range(index - 19, index + 1)
    ]
    return pstdev(returns) * sqrt(365)


def sized(bars: list[Bar], lots: Lots, start: int, end: int, mode: str) -> dict:
    """Replay 28-day momentum with a smaller or volatility-scaled sleeve."""
    rule = next(rule for rule in RULES if rule.name == "mom_28")
    costs = policy()
    index = {bar.start: i for i, bar in enumerate(bars)}
    first, last = index[start], index[end - DAY]
    cash, quantity, debit = costs.cash, 0.0, 0.0
    trades = wins = 0
    desire = bars[first - 1].close > bars[first - 1 - rule.length].close
    for i in range(first, last + 1):
        bar = bars[i]
        final = i == last
        if bar.volume and desire and quantity == 0 and not final:
            fraction = (
                0.5 if mode == "half" else min(1.0, 0.40 / _vol(bars, i - 1))
            )
            budget = cash * fraction
            unit = unit_cost(bar.open, costs)
            quantity = lots.round_down(budget / unit, bar.open)
            debit = quantity * unit
            cash -= debit
        elif bar.volume and quantity and (final or not desire):
            price = bar.close if final else bar.open
            credit = quantity * proceeds(price, costs)
            cash += credit
            trades += 1
            wins += int(credit > debit)
            quantity = 0.0
        if not final:
            desire = bar.close > bars[i - rule.length].close
    return {"trades": trades, "wins": wins, "net_usdt": cash - costs.cash}


def _leader(raw: dict[str, list[Bar]], day: int) -> str | None:
    best_name, best_return = None, 0.0
    for symbol, bars in raw.items():
        by_start = {bar.start: i for i, bar in enumerate(bars)}
        i = by_start[day]
        change = bars[i].close / bars[i - 28].close - 1
        if change > best_return:
            best_name, best_return = symbol, change
    return best_name


def cross_section(raw: dict[str, list[Bar]], start: int, end: int) -> dict:
    """Hold only the strongest positive 28-day coin, else stay in cash."""
    costs = policy()
    cash = costs.cash * len(LOT_PRECISION)
    held, quantity, debit, trades, wins = None, 0.0, 0.0, 0, 0
    days = list(range(start, end, DAY))
    desire = _leader(raw, start - DAY)
    by_coin = {
        symbol: {bar.start: bar for bar in bars} for symbol, bars in raw.items()
    }
    for offset, day in enumerate(days):
        final = offset == len(days) - 1
        if held and quantity and (final or desire != held):
            bar = by_coin[held][day]
            price = bar.close if final else bar.open
            credit = quantity * proceeds(price, costs)
            cash += credit
            trades += 1
            wins += int(credit > debit)
            held, quantity = None, 0.0
        if desire and held is None and not final:
            bar = by_coin[desire][day]
            unit = unit_cost(bar.open, costs)
            quantity = Lots(LOT_PRECISION[desire], 5).round_down(
                cash / unit, bar.open
            )
            debit = quantity * unit
            cash -= debit
            held = desire if quantity else None
        if not final:
            desire = _leader(raw, day)
    return {
        "rule": "cross_28",
        "trades": trades,
        "wins": wins,
        "net_usdt": cash - costs.cash * len(LOT_PRECISION),
    }


def _portfolio(raw: dict[str, list[Bar]], rule: Rule, step: int) -> dict:
    coins = {
        symbol: replay_rule(
            bars,
            rule,
            Lots(LOT_PRECISION[symbol], 5),
            SELECT_START,
            SELECT_END,
            step,
        )
        for symbol, bars in raw.items()
    }
    net = sum(coin["net_usdt"] for coin in coins.values())
    return {
        "rule": rule.name,
        "trades": sum(coin["trades"] for coin in coins.values()),
        "wins": sum(coin["wins"] for coin in coins.values()),
        "net_usdt": net,
    }


def search(daily: dict[str, list[Bar]], six: dict[str, list[Bar]]) -> dict:
    """Rank the broadened grid on 2023-2024. Do not treat holdout as fresh."""
    rows = [_portfolio(daily, rule, DAY) for rule in candidates()]
    for mode in ("half", "vol"):
        coins = [
            sized(
                daily[symbol],
                Lots(LOT_PRECISION[symbol], 5),
                SELECT_START,
                SELECT_END,
                mode,
            )
            for symbol in LOT_PRECISION
        ]
        rows.append(
            {
                "rule": f"mom_28_{mode}",
                "trades": sum(coin["trades"] for coin in coins),
                "wins": sum(coin["wins"] for coin in coins),
                "net_usdt": sum(coin["net_usdt"] for coin in coins),
            }
        )
    rows.append(cross_section(daily, SELECT_START, SELECT_END))
    for lookback in (28, 56, 112):
        rule = Rule(f"six_mom_{lookback}", "mom", lookback)
        row = _portfolio(six, rule, SIX_HOURS)
        rows.append(row)
    ranked = _rank([row for row in rows if row["trades"] >= 3])
    winner = ranked[0]
    deployed = next(rule for rule in RULES if rule.name == "mom_28")
    baseline = score(daily, deployed, SELECT_START, SELECT_END)
    return {
        "selection_rows": len(rows),
        "top": ranked[:12],
        "winner": winner,
        "deployed_mom_28": {
            "trades": baseline["trades"],
            "net_usdt": baseline["net_usdt"],
        },
        "holdout_note": "Holdout already opened; not used to choose.",
        "buy_hold": score(daily, RULES[0], SELECT_START, SELECT_END)[
            "net_usdt"
        ],
    }


def _six(path: Path) -> dict[str, list[Bar]]:
    return {
        symbol: rollup(load_csv(path / f"{symbol}USDT.csv"), 360)
        for symbol in LOT_PRECISION
    }


def main() -> None:
    """Print the broadened selection ranking."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", type=Path, required=True)
    parser.add_argument("--fifteen", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    daily = {
        symbol: load_daily(args.daily / f"{symbol}USDT.csv")
        for symbol in LOT_PRECISION
    }
    report = search(daily, _six(args.fifteen))
    text = json.dumps(report, indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
