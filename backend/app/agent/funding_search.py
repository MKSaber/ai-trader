"""Score the frozen funding hedge on public Binance archives."""

import argparse
import json
from pathlib import Path

from app.agent.binance import LOT_PRECISION
from app.agent.funding import load_days, load_funding, replay_coin
from app.agent.trend import FX, cash_usdt

WINDOWS = {
    "2023": (1_672_531_200, 1_704_067_200),
    "2024": (1_704_067_200, 1_735_689_600),
    "later": (1_735_689_600, 1_796_083_200),  # 2025-01-01 to 2026-12-01
    "full": (1_672_531_200, 1_796_083_200),  # 2023-01-01 to 2026-12-01
}


def score(root: Path, start: int, end: int, *, gated: bool) -> dict:
    """Sum the three coin hedges for one window and rule."""
    coins = {}
    for symbol in LOT_PRECISION:
        pair = f"{symbol}USDT"
        coins[symbol] = replay_coin(
            load_days(root / f"{pair}-spot.csv"),
            load_days(root / f"{pair}-perp.csv"),
            load_funding(root / f"{pair}-funding.csv"),
            cash_usdt(),
            start,
            end,
            gated=gated,
        )
    net = sum(coin["net_usdt"] for coin in coins.values())
    return {
        "trades": sum(coin["trades"] for coin in coins.values()),
        "funding_usdt": sum(coin["funding_usdt"] for coin in coins.values()),
        "net_usdt": net,
        "net_fixed_gbp": net * FX,
        "coins": coins,
    }


def main() -> None:
    """Print both frozen hedge rules for each window."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    report = {}
    for name, (start, end) in WINDOWS.items():
        report[name] = {
            "always": score(args.data, start, end, gated=False),
            "gated": score(args.data, start, end, gated=True),
        }
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
