"""Further trend research. 2023 chooses, 2024 confirms, 2022 is unused."""

import argparse
import json
from datetime import UTC, datetime
from math import sqrt
from pathlib import Path
from statistics import fmean, pstdev

from app.agent.binance import LOT_PRECISION
from app.agent.domain import Bar
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.trend import DAY, policy
from app.agent.trend_search import load_daily

SELECT = (1_672_531_200, 1_704_067_200)  # 2023
CONFIRM = (1_704_067_200, 1_735_689_600)  # 2024
UNUSED = (1_640_995_200, 1_672_531_200)  # 2022
SEEN = (1_735_689_600, 1_797_638_400)  # 2025-01-01 to 2026-12-19
NAMES = (
    "mom_28",
    "mom_30",
    "mom_30_step3",
    "mom_28_sma200",
    "mom_28_btc200",
    "ema_16_64",
    "mom_28_week",
    "mom_28_trail",
    "mom_28_crash",
    "inverse_vol",
    "ensemble",
)


def _ema(bars: list[Bar], index: int, length: int) -> float:
    start = max(0, index - length * 4)
    alpha = 2 / (length + 1)
    value = bars[start].close
    for bar in bars[start + 1 : index + 1]:
        value = alpha * bar.close + (1 - alpha) * value
    return value


def _atr(bars: list[Bar], index: int) -> float:
    ranges = []
    for i in range(index - 13, index + 1):
        prev = bars[i - 1].close
        ranges.append(max(bars[i].high, prev) - min(bars[i].low, prev))
    return fmean(ranges)


def _sunday(stamp: int) -> bool:
    return datetime.fromtimestamp(stamp, UTC).weekday() == 6


def _ensemble(bars: list[Bar], index: int) -> bool:
    close = bars[index].close
    votes = (
        close > bars[index - 28].close,
        close > fmean(bar.close for bar in bars[index - 49 : index + 1]),
        close > max(bar.high for bar in bars[index - 20 : index]),
    )
    return sum(votes) >= 2


def desire(name: str, bars: list[Bar], index: int, long: bool) -> bool:
    """Coin-level signal from closes through index only."""
    close = bars[index].close
    held = {
        "mom_28_week": not _sunday(bars[index].start),
        "mom_30_step3": (bars[index].start // DAY) % 3 != 0,
    }
    if held.get(name) and index:
        return long
    checks = {
        "mom_28": lambda: close > bars[index - 28].close,
        "mom_28_week": lambda: close > bars[index - 28].close,
        "mom_30": lambda: close > bars[index - 30].close,
        "mom_30_step3": lambda: close > bars[index - 30].close,
        "ema_16_64": lambda: _ema(bars, index, 16) > _ema(bars, index, 64),
        "ensemble": lambda: _ensemble(bars, index),
        "mom_28_sma200": lambda: close > bars[index - 28].close
        and close > fmean(bar.close for bar in bars[index - 199 : index + 1]),
    }
    if name not in checks:
        raise ValueError(name)
    return checks[name]()


def _fill(
    cash: float,
    quantity: float,
    debit: float,
    price: float,
    budget: float,
    lots: Lots,
) -> tuple[float, float, float]:
    unit = unit_cost(price, policy())
    bought = lots.round_down(budget / unit, price)
    if bought <= 0:
        return cash, quantity, debit
    spent = bought * unit
    return cash - spent, quantity + bought, debit + spent


def replay_coin(
    bars: list[Bar],
    name: str,
    lots: Lots,
    start: int,
    end: int,
    gate: list[bool] | None = None,
) -> dict:
    """Trade one sleeve. An optional gate can veto a long signal."""
    costs = policy()
    index = {bar.start: i for i, bar in enumerate(bars)}
    first, last = index[start], index[end - DAY]
    cash, quantity, debit = costs.cash, 0.0, 0.0
    trades = wins = 0
    peak = 0.0
    want = _wanted(name, bars, first - 1, False, gate, 0.0, 0.0)
    for i in range(first, last + 1):
        bar = bars[i]
        final = i == last
        cash, quantity, debit, trades, wins, peak = _trade_bar(
            bar, want, cash, quantity, debit, trades, wins, lots, final, peak
        )
        if not final:
            want = _wanted(name, bars, i, quantity > 0, gate, peak, quantity)
            if name == "mom_28_trail" and quantity:
                peak = max(peak, bar.close)
    return {"trades": trades, "wins": wins, "net_usdt": cash - costs.cash}


def _wanted(
    name: str,
    bars: list[Bar],
    index: int,
    long: bool,
    gate: list[bool] | None,
    peak: float,
    quantity: float,
) -> bool:
    signal = "mom_28" if name == "mom_28_trail" else name
    want = desire(signal, bars, index, long)
    if gate is not None:
        want = want and gate[index]
    if name == "mom_28_trail" and quantity:
        want = want and bars[index].close >= peak - 3 * _atr(bars, index)
    return want


def _trade_bar(
    bar: Bar,
    want: bool,
    cash: float,
    quantity: float,
    debit: float,
    trades: int,
    wins: int,
    lots: Lots,
    final: bool,
    peak: float,
) -> tuple[float, float, float, int, int, float]:
    costs = policy()
    if bar.volume and want and quantity == 0 and not final:
        cash, quantity, debit = _fill(
            cash, quantity, debit, bar.open, cash, lots
        )
        peak = bar.open
    elif bar.volume and quantity and (final or not want):
        price = bar.close if final else bar.open
        credit = quantity * proceeds(price, costs)
        cash += credit
        trades += 1
        wins += int(credit > debit)
        quantity = 0.0
        debit = 0.0
    return cash, quantity, debit, trades, wins, peak


def _btc_gate(btc: list[Bar]) -> list[bool]:
    flags = []
    for i, bar in enumerate(btc):
        if i < 199:
            flags.append(False)
            continue
        average = fmean(item.close for item in btc[i - 199 : i + 1])
        flags.append(bar.close > average)
    return flags


def _market(raw: dict[str, list[Bar]], index: int) -> float:
    return fmean(bars[index].close / bars[0].close for bars in raw.values())


def replay_crash(raw: dict[str, list[Bar]], start: int, end: int) -> dict:
    """Half-size each sleeve while the equal-weight book is in a crash."""
    # Implemented as three sleeves whose budgets shrink together.
    costs = policy()
    stamps = [bar.start for bar in raw["BTC"]]
    index = {stamp: i for i, stamp in enumerate(stamps)}
    first, last = index[start], index[end - DAY]
    books = {
        symbol: {
            "cash": costs.cash,
            "qty": 0.0,
            "debit": 0.0,
            "trades": 0,
            "wins": 0,
        }
        for symbol in raw
    }
    wants = {
        symbol: raw[symbol][first - 1].close > raw[symbol][first - 29].close
        for symbol in raw
    }
    for i in range(first, last + 1):
        final = i == last
        crash = _market(raw, i - 1) < 0.85 * max(
            _market(raw, j) for j in range(i - 90, i)
        )
        fraction = 0.5 if crash else 1.0
        for symbol, bars in raw.items():
            book = books[symbol]
            bar = bars[i]
            lots = Lots(LOT_PRECISION[symbol], 5)
            _step(book, bar, wants[symbol], fraction, lots, final)
        if not final:
            wants = {
                symbol: bars[i].close > bars[i - 28].close
                for symbol, bars in raw.items()
            }
    net = sum(book["cash"] - costs.cash for book in books.values())
    return {
        "trades": sum(book["trades"] for book in books.values()),
        "wins": sum(book["wins"] for book in books.values()),
        "net_usdt": net,
    }


def _step(
    book: dict,
    bar: Bar,
    want: bool,
    fraction: float,
    lots: Lots,
    final: bool,
) -> None:
    costs = policy()
    if bar.volume and want and book["qty"] == 0 and not final:
        unit = unit_cost(bar.open, costs)
        qty = lots.round_down(book["cash"] * fraction / unit, bar.open)
        book["qty"] = qty
        book["debit"] = qty * unit
        book["cash"] -= book["debit"]
    elif bar.volume and book["qty"] and (final or not want):
        price = bar.close if final else bar.open
        credit = book["qty"] * proceeds(price, costs)
        book["cash"] += credit
        book["trades"] += 1
        book["wins"] += int(credit > book["debit"])
        book["qty"] = 0.0
        book["debit"] = 0.0


def _vol(bars: list[Bar], index: int) -> float:
    returns = [
        bars[i].close / bars[i - 1].close - 1
        for i in range(index - 19, index + 1)
    ]
    return max(pstdev(returns) * sqrt(365), 1e-6)


def replay_inverse(raw: dict[str, list[Bar]], start: int, end: int) -> dict:
    """Weekly inverse-volatility weights across coins with positive momentum."""
    costs = policy()
    stamps = [bar.start for bar in raw["BTC"]]
    index = {stamp: i for i, stamp in enumerate(stamps)}
    first, last = index[start], index[end - DAY]
    total = costs.cash * len(raw)
    cash, trades, wins = total, 0, 0
    held = {symbol: 0.0 for symbol in raw}
    debit = {symbol: 0.0 for symbol in raw}
    target = _weights(raw, first - 1)
    for i in range(first, last + 1):
        final = i == last
        equity = cash + sum(
            held[symbol] * raw[symbol][i].open for symbol in raw
        )
        for symbol, bars in raw.items():
            cash, trades, wins = _reweight(
                cash,
                held,
                debit,
                symbol,
                bars[i],
                0.0 if final else target[symbol] * equity,
                trades,
                wins,
            )
        if not final and _sunday(stamps[i]):
            target = _weights(raw, i)
    return {"trades": trades, "wins": wins, "net_usdt": cash - total}


def _weights(raw: dict[str, list[Bar]], index: int) -> dict[str, float]:
    raw_weight = {}
    for symbol, bars in raw.items():
        if bars[index].close > bars[index - 28].close:
            raw_weight[symbol] = 1 / _vol(bars, index)
    scale = sum(raw_weight.values())
    return {
        symbol: raw_weight.get(symbol, 0.0) / scale if scale else 0.0
        for symbol in raw
    }


def _reweight(
    cash: float,
    held: dict[str, float],
    debit: dict[str, float],
    symbol: str,
    bar: Bar,
    target_value: float,
    trades: int,
    wins: int,
) -> tuple[float, int, int]:
    costs = policy()
    price = bar.open
    current = held[symbol] * price
    lots = Lots(LOT_PRECISION[symbol], 5)
    if target_value + 1 < current and held[symbol]:
        sell = (
            held[symbol]
            if target_value <= 0
            else held[symbol] * (1 - target_value / current)
        )
        sell = lots.round_down(sell, price) or (
            held[symbol] if target_value <= 0 else 0.0
        )
        if sell:
            credit = sell * proceeds(price, costs)
            cash += credit
            held[symbol] -= sell
            trades += 1
            wins += int(credit > debit[symbol] * sell / (sell + held[symbol]))
    elif target_value > current + 5 and cash > 5:
        unit = unit_cost(price, costs)
        buy = lots.round_down(min(cash, target_value - current) / unit, price)
        if buy:
            spent = buy * unit
            cash -= spent
            held[symbol] += buy
            debit[symbol] += spent
    return cash, trades, wins


def score(raw: dict[str, list[Bar]], name: str, start: int, end: int) -> dict:
    """Score one frozen candidate on one window."""
    if name == "mom_28_crash":
        row = replay_crash(raw, start, end)
    elif name == "inverse_vol":
        row = replay_inverse(raw, start, end)
    else:
        gate = _btc_gate(raw["BTC"]) if name == "mom_28_btc200" else None
        signal = "mom_28" if name == "mom_28_btc200" else name
        coins = [
            replay_coin(
                raw[symbol],
                signal,
                Lots(LOT_PRECISION[symbol], 5),
                start,
                end,
                gate,
            )
            for symbol in LOT_PRECISION
        ]
        row = {
            "trades": sum(coin["trades"] for coin in coins),
            "wins": sum(coin["wins"] for coin in coins),
            "net_usdt": sum(coin["net_usdt"] for coin in coins),
        }
    return {"rule": name, **row}


def choose(rows: list[dict]) -> dict | None:
    """Pick the 2023 winner. Later windows are not inputs."""
    eligible = [
        row for row in rows if row["trades"] >= 3 and row["net_usdt"] > 0
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda row: (row["net_usdt"], row["trades"]))


def search(raw: dict[str, list[Bar]]) -> dict:
    """Choose on 2023, confirm on 2024, then open unused 2022 once."""
    table = [score(raw, name, *SELECT) for name in NAMES]
    winner = choose(table)
    report = {
        "selection": table,
        "winner": winner,
        "confirm": None,
        "unused": None,
        "seen": None,
        "accepted": False,
        "baseline": "mom_28",
    }
    if winner is None:
        return report
    report["confirm"] = {
        "winner": score(raw, winner["rule"], *CONFIRM),
        "mom_28": score(raw, "mom_28", *CONFIRM),
    }
    if winner["rule"] == "mom_28":
        return report
    if (
        report["confirm"]["winner"]["net_usdt"]
        <= report["confirm"]["mom_28"]["net_usdt"]
    ):
        return report
    report["unused"] = {
        "winner": score(raw, winner["rule"], *UNUSED),
        "mom_28": score(raw, "mom_28", *UNUSED),
    }
    report["accepted"] = (
        report["unused"]["winner"]["net_usdt"]
        > report["unused"]["mom_28"]["net_usdt"]
    )
    if report["accepted"]:
        report["seen"] = score(raw, winner["rule"], *SEEN)
    return report


def main() -> None:
    """Print the further-research report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    raw = {
        symbol: load_daily(args.data / f"{symbol}USDT.csv")
        for symbol in LOT_PRECISION
    }
    report = search(raw)
    text = json.dumps(report, indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
