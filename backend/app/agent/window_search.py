"""Search frozen candle windows without using the holdout to choose."""

import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

import httpx

from app.agent.binance import LOT_PRECISION
from app.agent.candles import BASE, Window, fill, observe_window, rollup
from app.agent.domain import Bar, Book, Policy
from app.agent.execution import Lots, sell
from app.agent.replay import Run, advance
from app.agent.strategy import decide

SELECT_START = 1_672_531_200  # 2023-01-01 00:00 UTC
SELECT_END = 1_735_689_600  # 2025-01-01 00:00 UTC
HOLD_END = 1_758_240_000  # 2025-09-19 00:00 UTC
SEEN_END = 1_797_638_400  # 2026-12-19 00:00 UTC
DATA_START = 1_661_990_400  # 2022-09-01 00:00 UTC
FX = 0.747
CASH_GBP = 5000.0
MIN_TRADES = 30
INTERVALS = (15, 60, 240, 1440)
LOOKBACKS = (24, 48, 96)
LEVELS = (6, 12, 24)
HORIZONS = (4, 8, 16)
BASELINE = Window(15, 48, 12, 8)


def configs() -> list[Window]:
    """Return the predeclared grid. Level windows cannot exceed lookback."""
    return [
        Window(minutes, lookback, level, horizon)
        for minutes in INTERVALS
        for lookback in LOOKBACKS
        for level in LEVELS
        if level <= lookback
        for horizon in HORIZONS
    ]


def cash_usdt() -> float:
    """Split the sterling book equally after the fixed research FX rate."""
    return CASH_GBP / FX / len(LOT_PRECISION)


def policy_for(window: Window) -> Policy:
    """Reuse the paper risk budget with Binance spot costs."""
    return Policy(
        interval=window.minutes,
        horizon=window.horizon,
        cash=cash_usdt(),
        commission_bps=10,
    )


def _rows(payload: list, start: int, end: int) -> list[Bar]:
    bars = []
    for row in payload:
        stamp = int(row[0]) // 1000
        if stamp < start or stamp >= end:
            continue
        bars.append(
            Bar(
                start=stamp,
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                volume=float(row[5]),
            )
        )
    return bars


def _page(client: httpx.Client, symbol: str, cursor: int, end: int) -> list:
    for attempt in range(4):
        response = client.get(
            "https://data-api.binance.vision/api/v3/klines",
            params={
                "symbol": f"{symbol}USDT",
                "interval": "15m",
                "startTime": cursor * 1000,
                "endTime": end * 1000 - 1,
                "limit": 1000,
            },
        )
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        time.sleep(2**attempt)
    raise ValueError(f"Rate limited while downloading {symbol}")


def download(client: httpx.Client, symbol: str, path: Path) -> int:
    """Publish a gap-filled 15-minute CSV only after the range is complete."""
    if path.exists():
        load_csv(path)
        return -1
    collected: list[Bar] = []
    cursor = DATA_START
    while cursor < SEEN_END:
        page = _rows(_page(client, symbol, cursor, SEEN_END), cursor, SEEN_END)
        if not page:
            raise ValueError(f"Empty {symbol} page at {cursor}")
        collected.extend(page)
        cursor = page[-1].start + BASE
    if collected[-1].start != SEEN_END - BASE:
        raise ValueError(f"Incomplete {symbol} download")
    bars, inserted = fill(collected, DATA_START, SEEN_END)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    with temporary.open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["start", "open", "high", "low", "close", "volume"])
        for bar in bars:
            writer.writerow(
                [bar.start, bar.open, bar.high, bar.low, bar.close, bar.volume]
            )
    temporary.replace(path)
    return inserted


def load_csv(path: Path) -> list[Bar]:
    """Read a previously filled snapshot and reject a broken clock."""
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
    if not bars or bars[0].start != DATA_START:
        raise ValueError(f"Unexpected snapshot start in {path.name}")
    if bars[-1].start != SEEN_END - BASE:
        raise ValueError(f"Unexpected snapshot end in {path.name}")
    for previous, bar in zip(bars, bars[1:], strict=False):
        if bar.start - previous.start != BASE:
            raise ValueError(f"Gap remains in {path.name}")
    return bars


def digest(path: Path) -> str:
    """Return the SHA-256 of a published snapshot."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _close(run: Run, bar: Bar, policy: Policy) -> None:
    if not run.book.position or not bar.volume:
        if run.book.position:
            raise ValueError("No executable print to close the window")
        return
    end = bar.start + policy.seconds
    run.book, trade = sell(run.book, bar.close, end, "window_end", policy)
    run.trades.append(trade)


def replay_window(
    bars: list[Bar],
    window: Window,
    lots: Lots,
    start: int,
    end: int,
) -> dict:
    """Trade only inside [start, end). History before start stays causal."""
    policy = policy_for(window)
    index = {bar.start: i for i, bar in enumerate(bars)}
    if start not in index or end - policy.seconds not in index:
        raise ValueError("Window bounds are outside the candle series")
    first = index[start]
    last = index[end - policy.seconds]
    if first <= window.lookback:
        raise ValueError("Need a full lookback before the first trade")
    run = Run(Book(cash=policy.cash, peak=policy.cash), lots=lots)
    for i in range(first - 1, last):
        signal = observe_window(bars, i, window)
        choice = decide(run.book, signal, policy, None, baseline=True)
        run.reasons[choice.reason] += 1
        advance(
            run,
            bars[i + 1],
            policy,
            enter=choice.reason == "enter",
            signal=signal,
        )
    _close(run, bars[last], policy)
    wins = sum(trade.net_gbp > 0 for trade in run.trades)
    return {
        "trades": len(run.trades),
        "wins": wins,
        "net_usdt": run.book.cash - policy.cash,
        "drawdown_pct": 100 * run.book.worst_drawdown,
        "halted": run.book.halted,
        "opened": run.trades[0].position.opened if run.trades else None,
    }


def _series(raw: dict[str, list[Bar]], minutes: int) -> dict[str, list[Bar]]:
    return {symbol: rollup(bars, minutes) for symbol, bars in raw.items()}


def score(
    series: dict[str, list[Bar]], window: Window, start: int, end: int
) -> dict:
    """Sum three independent spot books. Cash stays inside each coin."""
    coins = {}
    for symbol, bars in series.items():
        lots = Lots(LOT_PRECISION[symbol], 5)
        coins[symbol] = replay_window(bars, window, lots, start, end)
    net = sum(coin["net_usdt"] for coin in coins.values())
    trades = sum(coin["trades"] for coin in coins.values())
    wins = sum(coin["wins"] for coin in coins.values())
    return {
        "minutes": window.minutes,
        "lookback": window.lookback,
        "level": window.level,
        "horizon": window.horizon,
        "trades": trades,
        "wins": wins,
        "net_usdt": net,
        "net_fixed_gbp": net * FX,
        "halted": [s for s, coin in coins.items() if coin["halted"]],
        "coins": coins,
    }


def choose(rows: list[dict]) -> dict | None:
    """Pick the selection winner. Holdout results are not an input."""
    eligible = [row for row in rows if row["trades"] >= MIN_TRADES]
    if not eligible:
        return None
    return max(
        eligible,
        key=lambda row: (row["net_usdt"], row["trades"], -row["minutes"]),
    )


def search(raw: dict[str, list[Bar]]) -> dict:
    """Rank the grid on the selection years, then open the holdout once."""
    table = []
    cached: dict[int, dict[str, list[Bar]]] = {}
    for window in configs():
        series = cached.setdefault(window.minutes, _series(raw, window.minutes))
        table.append(score(series, window, SELECT_START, SELECT_END))
        print(
            f"selected {window.minutes} {window.lookback} "
            f"{window.level} {window.horizon}",
            flush=True,
        )
    winner = choose(table)
    baseline = score(
        _series(raw, BASELINE.minutes), BASELINE, SELECT_START, SELECT_END
    )
    report = {
        "selection": {
            "start": SELECT_START,
            "end": SELECT_END,
            "min_trades": MIN_TRADES,
            "rows": table,
            "winner": winner,
            "baseline": baseline,
        },
        "holdout": None,
        "seen": None,
        "accepted": False,
    }
    if winner is None:
        return report
    chosen = Window(
        winner["minutes"],
        winner["lookback"],
        winner["level"],
        winner["horizon"],
    )
    holdout = score(_series(raw, chosen.minutes), chosen, SELECT_END, HOLD_END)
    seen = score(_series(raw, chosen.minutes), chosen, HOLD_END, SEEN_END)
    report["holdout"] = holdout
    report["seen"] = seen
    report["accepted"] = (
        winner["net_usdt"] > 0
        and holdout["net_usdt"] > 0
        and holdout["trades"] >= 8
    )
    return report


def main() -> None:
    """Download once, then emit the frozen search report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        with httpx.Client(
            timeout=30, transport=httpx.HTTPTransport(retries=2)
        ) as client:
            for symbol in LOT_PRECISION:
                path = args.data / f"{symbol}USDT.csv"
                inserted = download(client, symbol, path)
                print(f"{path} gaps_filled={inserted} sha256={digest(path)}")
    raw = {
        symbol: load_csv(args.data / f"{symbol}USDT.csv")
        for symbol in LOT_PRECISION
    }
    if args.out is None and args.download:
        return
    report = search(raw)
    text = json.dumps(report, indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
