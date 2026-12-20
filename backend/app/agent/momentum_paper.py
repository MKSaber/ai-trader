"""Paper-only forward worker for the frozen 28-day momentum rule."""

import argparse
import json
import time
from pathlib import Path

import httpx

from app.agent.binance import LOT_PRECISION
from app.agent.domain import Bar
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.trend import DAY, RULES, cash_usdt, policy, want_long
from app.agent.trend_search import FROZEN

RULE = next(item for item in RULES if item.name == FROZEN)
HOST = "https://data-api.binance.vision"


def closed_bars(rows: list, now: int) -> list[Bar]:
    """Keep only daily candles whose close is already known."""
    bars = []
    for row in rows:
        start = int(row[0]) // 1000
        if start + DAY <= now:
            bars.append(
                Bar(
                    start=start,
                    open=float(row[1]),
                    high=float(row[2]),
                    low=float(row[3]),
                    close=float(row[4]),
                    volume=float(row[5]),
                )
            )
    if len(bars) <= RULE.length:
        raise ValueError("Not enough closed daily candles")
    return bars


def fresh_book() -> dict:
    """Start one coin flat, with its share of the paper book."""
    return {
        "cash": cash_usdt(),
        "quantity": 0.0,
        "debit": 0.0,
        "last_day": 0,
        "price": None,
        "action": "initial",
    }


def decide(book: dict, bars: list[Bar], price: float, symbol: str) -> dict:
    """Act once per newly closed day, at the public price then available."""
    day = bars[-1].start
    if day <= book["last_day"]:
        return book
    desire = want_long(bars, len(bars) - 1, RULE, book["quantity"] > 0)
    costs = policy()
    updated = dict(book)
    updated["last_day"] = day
    updated["price"] = price
    if desire and book["quantity"] == 0:
        debit = unit_cost(price, costs)
        quantity = Lots(LOT_PRECISION[symbol], 5).round_down(
            book["cash"] / debit, price
        )
        if quantity <= 0:
            updated["action"] = "unfilled"
            return updated
        updated["cash"] = book["cash"] - quantity * debit
        updated["quantity"] = quantity
        updated["debit"] = quantity * debit
        updated["action"] = "buy"
        return updated
    if not desire and book["quantity"] > 0:
        credit = book["quantity"] * proceeds(price, costs)
        updated["cash"] = book["cash"] + credit
        updated["quantity"] = 0.0
        updated["action"] = "sell"
        return updated
    updated["action"] = "hold" if book["quantity"] else "flat"
    return updated


def _get(client: httpx.Client, path: str, **params: str | int) -> list | dict:
    response = client.get(f"{HOST}{path}", params=params)
    response.raise_for_status()
    return response.json()


def poll(client: httpx.Client, state: dict, now: int) -> dict:
    """Update every coin from public candles and the public last price."""
    books = {}
    for symbol in LOT_PRECISION:
        rows = _get(
            client,
            "/api/v3/klines",
            symbol=f"{symbol}USDT",
            interval="1d",
            limit=60,
        )
        ticker = _get(client, "/api/v3/ticker/price", symbol=f"{symbol}USDT")
        books[symbol] = decide(
            state["books"][symbol],
            closed_bars(rows, now),
            float(ticker["price"]),
            symbol,
        )
    return {"rule": FROZEN, "paper": True, "books": books}


def load_state(path: Path) -> dict:
    """Reopen a paper book. A missing file starts flat."""
    if not path.exists():
        return {
            "rule": FROZEN,
            "paper": True,
            "books": {symbol: fresh_book() for symbol in LOT_PRECISION},
        }
    state = json.loads(path.read_text())
    if state.get("rule") != FROZEN:
        raise ValueError("State belongs to a different rule")
    return state


def save_state(path: Path, state: dict) -> None:
    """Replace the paper snapshot after a complete poll."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(state, indent=2, allow_nan=False))
    temporary.replace(path)


def main() -> None:
    """Watch public prices, or print the saved paper books."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.status:
        print(json.dumps(load_state(args.state), indent=2, allow_nan=False))
        return
    with httpx.Client(timeout=20) as client:
        while True:
            state = poll(client, load_state(args.state), int(time.time()))
            save_state(args.state, state)
            print(json.dumps(state, allow_nan=False), flush=True)
            if args.once:
                return
            time.sleep(300)


if __name__ == "__main__":
    main()
