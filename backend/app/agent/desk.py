"""Paper desk for a trader's own spot decisions. No exchange orders."""

import argparse
import json
import time
from pathlib import Path

import httpx

from app.agent.binance import LOT_PRECISION
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.trend import FX, cash_usdt, policy

HOST = "https://data-api.binance.vision"
HALT = 0.10
MAX_FRACTION = 1 / 3


def fresh() -> dict:
    """Start the three sleeves flat."""
    sleeve = cash_usdt()
    return {
        "paper": True,
        "halted": False,
        "peak": sleeve * len(LOT_PRECISION),
        "books": {
            symbol: {"cash": sleeve, "quantity": 0.0, "debit": 0.0}
            for symbol in LOT_PRECISION
        },
        "trades": [],
    }


def equity(state: dict, prices: dict[str, float]) -> float:
    """Liquidation value of cash plus open coins after exit costs."""
    costs = policy()
    total = 0.0
    for symbol, book in state["books"].items():
        total += book["cash"]
        if book["quantity"]:
            total += book["quantity"] * proceeds(prices[symbol], costs)
    return total


def buy(state: dict, symbol: str, price: float, now: int) -> dict:
    """Buy one sleeve's coin if the desk is open and the coin is flat."""
    _known(symbol)
    if state["halted"]:
        raise ValueError("Desk is halted")
    book = state["books"][symbol]
    if book["quantity"]:
        raise ValueError(f"{symbol} is already long")
    costs = policy()
    budget = min(book["cash"], state["peak"] * MAX_FRACTION)
    unit = unit_cost(price, costs)
    quantity = Lots(LOT_PRECISION[symbol], 5).round_down(budget / unit, price)
    if quantity <= 0:
        raise ValueError("Order is below the lot or cash limit")
    debit = quantity * unit
    book["cash"] -= debit
    book["quantity"] = quantity
    book["debit"] = debit
    state["trades"].append(
        {
            "symbol": symbol,
            "side": "buy",
            "price": price,
            "quantity": quantity,
            "time": now,
        }
    )
    return state


def sell(state: dict, symbol: str, price: float, now: int) -> dict:
    """Close one coin. A halt still allows this exit."""
    _known(symbol)
    book = state["books"][symbol]
    if not book["quantity"]:
        raise ValueError(f"{symbol} is flat")
    credit = book["quantity"] * proceeds(price, policy())
    state["trades"].append(
        {
            "symbol": symbol,
            "side": "sell",
            "price": price,
            "quantity": book["quantity"],
            "net_usdt": credit - book["debit"],
            "time": now,
        }
    )
    book["cash"] += credit
    book["quantity"] = 0.0
    book["debit"] = 0.0
    return state


def mark(state: dict, prices: dict[str, float]) -> dict:
    """Update the peak and latch a halt. A halt blocks new buys."""
    value = equity(state, prices)
    state["peak"] = max(state["peak"], value)
    if (state["peak"] - value) / state["peak"] >= HALT:
        state["halted"] = True
    state["equity_usdt"] = value
    state["equity_gbp"] = value * FX
    return state


def _known(symbol: str) -> None:
    if symbol not in LOT_PRECISION:
        raise ValueError("Unknown coin")


def last_price(client: httpx.Client, symbol: str) -> float:
    """Read the public last price. This is not an order."""
    response = client.get(
        f"{HOST}/api/v3/ticker/price", params={"symbol": f"{symbol}USDT"}
    )
    response.raise_for_status()
    return float(response.json()["price"])


def load(path: Path) -> dict:
    """Open the paper desk, or start a new one."""
    if not path.exists():
        return fresh()
    return json.loads(path.read_text())


def save(path: Path, state: dict) -> None:
    """Write the desk after a completed action."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(state, indent=2, allow_nan=False))
    temporary.replace(path)


def main() -> None:
    """Record a paper buy or sale, or print the desk."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("action", choices=("buy", "sell", "status"))
    parser.add_argument("--symbol", choices=tuple(LOT_PRECISION))
    args = parser.parse_args()
    state = load(args.state)
    with httpx.Client(timeout=20) as client:
        prices = {
            symbol: last_price(client, symbol) for symbol in LOT_PRECISION
        }
        if args.action != "status":
            if args.symbol is None:
                parser.error("buy and sell need --symbol")
            action = buy if args.action == "buy" else sell
            state = action(
                state, args.symbol, prices[args.symbol], int(time.time())
            )
        state = mark(state, prices)
    save(args.state, state)
    print(json.dumps(state, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
