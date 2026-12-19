"""Read-only GBP market data adapters. No authenticated client exists here."""

import csv
from datetime import datetime, time
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from app.agent.domain import Bar, Policy, Quote
from app.agent.signals import validate_series

PAIRS = {"BTC": "XXBTZGBP", "ETH": "XETHZGBP", "SOL": "SOLGBP"}
LONDON = ZoneInfo("Europe/London")


def _snapshot(
    client: httpx.Client, resource: str, symbol: str, **params: int
) -> tuple[int, dict | list]:
    pair = PAIRS[symbol]
    response = client.get(
        f"https://api.kraken.com/0/public/{resource}",
        params={"pair": pair, **params},
    )
    response.raise_for_status()
    data = response.json()
    if data["error"]:
        raise ValueError(f"Kraken: {data['error']}")
    stamp = parsedate_to_datetime(response.headers["date"])
    return int(stamp.timestamp()), data["result"][pair]


def candles(client: httpx.Client, symbol: str, policy: Policy) -> list[Bar]:
    """Drop Kraken's always-present forming bar and check the final close."""
    stamp, rows = _snapshot(client, "OHLC", symbol, interval=policy.interval)
    if not isinstance(rows, list) or policy.asset != "spot":
        raise ValueError("Expected spot candles")
    bars = [
        Bar(
            start=row[0],
            open=row[1],
            high=row[2],
            low=row[3],
            close=row[4],
            volume=row[6],
        )
        for row in rows[:-1]
    ]
    validate_series(bars, policy)
    boundary = stamp - stamp % policy.seconds
    if bars[-1].start + policy.seconds != boundary:
        raise ValueError("Incomplete or stale candle snapshot")
    return bars


def quote(client: httpx.Client, symbol: str) -> Quote:
    """Fetch a bid and ask after making a decision, never before training."""
    stamp, data = _snapshot(client, "Depth", symbol, count=10)
    if not isinstance(data, dict):
        raise ValueError("Expected a depth snapshot")
    ask, bid = data["asks"][0], data["bids"][0]
    return Quote(
        timestamp=stamp,
        ask=ask[0],
        ask_size=ask[1],
        bid=bid[0],
        bid_size=bid[1],
    )


def _csv_bar(row: dict[str, str], equity: bool) -> Bar:
    stamp = datetime.fromisoformat(row["timestamp"])
    if stamp.tzinfo is None:
        raise ValueError("CSV requires timezone-aware bar starts")
    scale = {"GBP": 1, "GBX": 0.01}[row["currency"]]
    end = None
    if equity:
        local = stamp.astimezone(LONDON)
        if not time(8) <= local.time() < time(16, 30):
            raise ValueError("Outside the supported LSE full session")
        end = int(local.replace(hour=16, minute=30, second=0).timestamp())
    return Bar(
        start=int(stamp.timestamp()),
        volume=row["volume"],
        session_end=end,
        **{
            key: float(row[key]) * scale
            for key in ("open", "high", "low", "close")
        },
    )


def read_csv(path: Path, symbol: str, policy: Policy) -> list[Bar]:
    """Replay one symbol in file order using the existing intraday schema."""
    if policy.asset == "equity" and policy.interval == 60:
        raise ValueError("Use 5 or 15 minutes for full London sessions")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        bars = [
            _csv_bar(row, policy.asset == "equity")
            for row in csv.DictReader(handle)
            if row["symbol"] == symbol
        ]
    validate_series(bars, policy)
    if any(bar.start % policy.seconds for bar in bars):
        raise ValueError("Misaligned CSV timestamps")
    return bars
