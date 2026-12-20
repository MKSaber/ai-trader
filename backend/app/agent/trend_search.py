"""Select a daily trend rule on 2023-2024, then open the holdout once."""

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

from app.agent.binance import LOT_PRECISION
from app.agent.domain import Bar
from app.agent.execution import Lots
from app.agent.trend import FX, RULES, Rule, replay_rule

SELECT_START = 1_672_531_200
SELECT_END = 1_735_689_600
HOLD_END = 1_758_240_000
SEEN_END = 1_797_638_400
MIN_TRADES = 3
FROZEN = "mom_28"


def load_daily(path: Path) -> list[Bar]:
    """Read a continuous daily snapshot."""
    with path.open(newline="") as source:
        bars = [
            Bar(
                start=int(row["start"]),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row["volume"]),
            )
            for row in csv.DictReader(source)
        ]
    for previous, bar in zip(bars, bars[1:], strict=False):
        if bar.start - previous.start != 86_400:
            raise ValueError(f"Gap in {path.name}")
    return bars


def score(raw: dict[str, list[Bar]], rule: Rule, start: int, end: int) -> dict:
    """Sum the three coin books for one rule and window."""
    coins = {
        symbol: replay_rule(
            bars, rule, Lots(LOT_PRECISION[symbol], 5), start, end
        )
        for symbol, bars in raw.items()
    }
    net = sum(coin["net_usdt"] for coin in coins.values())
    return {
        "rule": rule.name,
        "trades": sum(coin["trades"] for coin in coins.values()),
        "wins": sum(coin["wins"] for coin in coins.values()),
        "net_usdt": net,
        "net_fixed_gbp": net * FX,
        "coins": coins,
    }


def choose(rows: list[dict]) -> dict | None:
    """Rank candidates only. Buy-and-hold cannot win the selection."""
    eligible = [
        row
        for row in rows
        if row["rule"] != "buy_hold" and row["trades"] >= MIN_TRADES
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda row: (row["net_usdt"], row["trades"]))


def search(raw: dict[str, list[Bar]]) -> dict:
    """Freeze the selection winner before scoring the holdout."""
    table = [score(raw, rule, SELECT_START, SELECT_END) for rule in RULES]
    winner = choose(table)
    report = {
        "selection": {"rows": table, "winner": winner},
        "holdout": None,
        "seen": None,
        "buy_hold": {
            "selection": score(raw, RULES[0], SELECT_START, SELECT_END),
            "holdout": score(raw, RULES[0], SELECT_END, HOLD_END),
            "seen": score(raw, RULES[0], HOLD_END, SEEN_END),
        },
        "accepted": False,
    }
    if winner is None:
        return report
    rule = next(item for item in RULES if item.name == winner["rule"])
    holdout = score(raw, rule, SELECT_END, HOLD_END)
    report["holdout"] = holdout
    report["seen"] = score(raw, rule, HOLD_END, SEEN_END)
    report["accepted"] = (
        winner["net_usdt"] > 0
        and holdout["net_usdt"] > 0
        and holdout["trades"] >= MIN_TRADES
    )
    return report


def _day(value: str) -> int:
    """Parse a UTC midnight date used as a replay bound."""
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp.timestamp() % 86_400:
        raise ValueError("Expected a UTC midnight timestamp")
    return int(stamp.timestamp())


def replay_frozen(raw: dict[str, list[Bar]], start: int, end: int) -> dict:
    """Replay only the rule that survived selection and the holdout."""
    rule = next(item for item in RULES if item.name == FROZEN)
    return score(raw, rule, start, end)


def main() -> None:
    """Print the frozen daily-rule report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--rule", choices=[FROZEN])
    parser.add_argument("--start", type=_day)
    parser.add_argument("--end", type=_day)
    args = parser.parse_args()
    raw = {
        symbol: load_daily(args.data / f"{symbol}USDT.csv")
        for symbol in LOT_PRECISION
    }
    if args.rule:
        if args.start is None or args.end is None or args.start >= args.end:
            parser.error("Replay needs an ordered --start and --end")
        report = replay_frozen(raw, args.start, args.end)
    else:
        report = search(raw)
    text = json.dumps(report, indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
