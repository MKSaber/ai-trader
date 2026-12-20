"""Paper forward book for the always-on funding hedge. No orders."""

import argparse
import json
import time
from pathlib import Path

import httpx

from app.agent.binance import LOT_PRECISION
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.funding import SPOT, _perp_buy, _perp_sell, utc_seconds
from app.agent.trend import FX, cash_usdt

RULE = "funding_always"
SPOT_HOST = "https://data-api.binance.vision"
PERP_HOST = "https://www.binance.com"
HISTORY = 100


def fresh() -> dict:
    """Start each coin flat, waiting to open the hedge."""
    return {
        "rule": RULE,
        "paper": True,
        "books": {symbol: _flat() for symbol in LOT_PRECISION},
    }


def _flat() -> dict:
    return {
        "cash": cash_usdt(),
        "quantity": 0.0,
        "last_funding": 0,
        "funding_usdt": 0.0,
        "spot": None,
        "perp": None,
    }


def open_hedge(book: dict, spot: float, perp: float, symbol: str) -> dict:
    """Buy spot and short the same perpetual quantity on paper."""
    if book["quantity"]:
        return book
    unit = unit_cost(spot, SPOT)
    quantity = Lots(LOT_PRECISION[symbol], 5).round_down(
        book["cash"] / unit, spot
    )
    if quantity <= 0:
        raise ValueError("Hedge is below the lot or cash limit")
    updated = dict(book)
    updated["cash"] = (
        book["cash"] - quantity * unit + quantity * _perp_sell(perp)
    )
    updated["quantity"] = quantity
    updated["spot"] = spot
    updated["perp"] = perp
    return updated


def settle(book: dict, prints: list[tuple[int, float, float]]) -> dict:
    """Credit new funding prints. The first poll only records the clock."""
    updated = dict(book)
    ordered = sorted(prints)
    if updated["quantity"] == 0 and updated["last_funding"] == 0:
        if not ordered:
            raise ValueError("Need a settled funding print before entry")
        updated["last_funding"] = ordered[-1][0]
        return updated
    _cover(updated, ordered)
    for stamp, rate, mark in ordered:
        if stamp <= updated["last_funding"]:
            continue
        if updated["quantity"]:
            paid = updated["quantity"] * mark * rate
            updated["cash"] += paid
            updated["funding_usdt"] += paid
        updated["last_funding"] = stamp
    return updated


def _cover(book: dict, prints: list[tuple[int, float, float]]) -> None:
    if not book["quantity"] or not prints:
        return
    if prints[0][0] > book["last_funding"] and all(
        stamp != book["last_funding"] for stamp, _, _ in prints
    ):
        raise ValueError("Funding history does not reach the last print")


def mark(book: dict, spot: float, perp: float) -> dict:
    """Liquidation value after closing both legs at the quoted prices."""
    updated = dict(book)
    value = updated["cash"]
    if updated["quantity"]:
        value += updated["quantity"] * proceeds(spot, SPOT)
        value -= updated["quantity"] * _perp_buy(perp)
    updated["spot"] = spot
    updated["perp"] = perp
    updated["equity_usdt"] = value
    updated["equity_gbp"] = value * FX
    return updated


def _get(client: httpx.Client, url: str, **params: str | int) -> object:
    response = client.get(url, params=params)
    response.raise_for_status()
    return response.json()


def poll_coin(client: httpx.Client, book: dict, symbol: str) -> dict:
    """Refresh one paper hedge from public spot and perpetual data."""
    pair = f"{symbol}USDT"
    spot = float(
        _get(client, f"{SPOT_HOST}/api/v3/ticker/price", symbol=pair)["price"]
    )
    perp = float(
        _get(client, f"{PERP_HOST}/fapi/v1/ticker/price", symbol=pair)["price"]
    )
    rows = _get(
        client,
        f"{PERP_HOST}/fapi/v1/fundingRate",
        symbol=pair,
        limit=HISTORY,
    )
    prints = [
        (
            utc_seconds(int(row["fundingTime"])),
            float(row["fundingRate"]),
            float(row["markPrice"]),
        )
        for row in rows
    ]
    updated = settle(book, prints)
    if updated["quantity"] == 0:
        updated = open_hedge(updated, spot, perp, symbol)
    return mark(updated, spot, perp)


def poll(client: httpx.Client, state: dict) -> dict:
    """Update all three paper hedges."""
    books = {
        symbol: poll_coin(client, state["books"][symbol], symbol)
        for symbol in LOT_PRECISION
    }
    return {"rule": RULE, "paper": True, "books": books}


def load(path: Path) -> dict:
    """Reopen the paper hedge, or start flat."""
    if not path.exists():
        return fresh()
    state = json.loads(path.read_text())
    if state.get("rule") != RULE or state.get("paper") is not True:
        raise ValueError("State belongs to a different paper book")
    return state


def save(path: Path, state: dict) -> None:
    """Replace the paper snapshot after a complete poll."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(state, indent=2, allow_nan=False))
    temporary.replace(path)


def main() -> None:
    """Watch public funding, or print the saved paper hedges."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.status:
        print(json.dumps(load(args.state), indent=2, allow_nan=False))
        return
    with httpx.Client(timeout=20) as client:
        while True:
            state = poll(client, load(args.state))
            save(args.state, state)
            print(json.dumps(state, allow_nan=False), flush=True)
            if args.once:
                return
            time.sleep(300)


if __name__ == "__main__":
    main()
