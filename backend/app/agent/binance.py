"""Download closed public Binance spot candles for repeatable offline runs."""

import argparse
import csv
import time
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from app.agent.domain import Bar

LOT_PRECISION = {"BTC": 5, "ETH": 4, "SOL": 3}
STEP = 300
PAGE = 1000


@dataclass(frozen=True)
class Market:
    """Aligned quarters and the return of their final five-minute candle."""

    bars: list[Bar]
    fast: list[float]


def _quarter(group: tuple[Bar, ...], start: int) -> Bar:
    if [b.start for b in group] != [start, start + STEP, start + 2 * STEP]:
        raise ValueError(f"Missing or out-of-order candle at {start}")
    return Bar(
        start=start,
        open=group[0].open,
        high=max(b.high for b in group),
        low=min(b.low for b in group),
        close=group[-1].close,
        volume=sum(b.volume for b in group),
    )


def load(path: Path, start: int, end: int) -> Market:
    """Reject partial or discontinuous input, including missing endpoints."""
    if start >= end or start % 900 or end % 900:
        raise ValueError("Invalid 15-minute range")
    bars, fast = [], []
    with path.open(newline="") as source:
        candles = (
            Bar(**row)
            for row in csv.DictReader(source)
            if start <= int(row["start"]) < end
        )
        for stamp, group in zip(
            range(start, end, 900), batched(candles, 3), strict=True
        ):
            bars.append(_quarter(group, stamp))
            fast.append(group[-1].close / group[-1].open - 1)
    return Market(bars, fast)


def timestamp(value: str) -> int:
    """Require an explicit timezone and a closed 15-minute boundary."""
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp.timestamp() % 900:
        raise ValueError("Expected an aligned, timezone-aware timestamp")
    if stamp.timestamp() > time.time():
        raise ValueError("Requested future data")
    return int(stamp.timestamp())


def download(
    client: httpx.Client, symbol: str, start: int, end: int, path: Path
) -> None:
    """Validate page boundaries before publishing each immutable CSV."""
    if start >= end or symbol not in LOT_PRECISION:
        raise ValueError("Invalid market or time range")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        load(path, start, end)
        return
    with TemporaryDirectory(dir=path.parent) as folder:
        snapshot = Path(folder) / path.name
        _write(client, symbol, start, end, snapshot)
        path.hardlink_to(snapshot)


def _write(
    client: httpx.Client, symbol: str, start: int, end: int, path: Path
) -> None:
    with path.open("x", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["start", "open", "high", "low", "close", "volume"])
        for left in range(start, end, STEP * PAGE):
            right = min(left + STEP * PAGE, end)
            rows = _page(client, symbol, left, right)
            for expected, row in zip(
                range(left, right, STEP), rows, strict=True
            ):
                bounds = expected * 1000, (expected + STEP) * 1000 - 1
                if (row[0], row[6]) != bounds:
                    raise ValueError(f"Invalid {symbol} candle at {expected}")
                writer.writerow([expected, *row[1:6]])


def _page(client: httpx.Client, symbol: str, start: int, end: int) -> list:
    response = client.get(
        "https://data-api.binance.vision/api/v3/klines",
        params={
            "symbol": f"{symbol}USDT",
            "interval": "5m",
            "startTime": start * 1000,
            "endTime": end * 1000 - 1,
            "limit": PAGE,
        },
    )
    response.raise_for_status()
    return response.json()


def main() -> None:
    """Fetch into a new directory; a failed run never replaces a snapshot."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=timestamp, required=True)
    parser.add_argument("--end", type=timestamp, required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    with httpx.Client(
        timeout=20, transport=httpx.HTTPTransport(retries=2)
    ) as client:
        for symbol in LOT_PRECISION:
            path = args.data / f"{symbol}USDT.csv"
            download(client, symbol, args.start, args.end, path)
            print(f"Saved {path}", flush=True)


if __name__ == "__main__":
    main()
