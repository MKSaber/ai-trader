"""Score frozen signal gates on 28-day momentum. 2023 chooses."""

import argparse
import csv
import json
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations
from math import sqrt
from pathlib import Path
from statistics import fmean, pstdev

from app.agent.binance import LOT_PRECISION
from app.agent.domain import Bar
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.funding import load_days, load_funding
from app.agent.trend import DAY, FX, policy
from app.agent.trend_search import load_daily

SELECT = (1_672_531_200, 1_704_067_200)
CONFIRM = (1_704_067_200, 1_735_689_600)
LATER = (1_735_689_600, 1_796_083_200)
SIGNALS = (
    "hk",
    "cn",
    "fed",
    "fund",
    "basis",
    "oi",
    "vol",
    "dxy",
    "yld",
)
FOMC = frozenset(
    {
        1_675_209_600,  # 2023-02-01
        1_679_443_200,
        1_683_072_000,
        1_686_700_800,
        1_690_329_600,
        1_695_168_000,
        1_698_796_800,
        1_702_425_600,
        1_706_659_200,  # 2024-01-31
        1_710_892_800,
        1_714_521_600,
        1_718_150_400,
        1_722_384_000,
        1_726_617_600,
        1_730_937_600,
        1_734_480_000,
        1_738_108_800,  # 2025-01-29
        1_742_342_400,
        1_746_576_000,
        1_750_204_800,
        1_753_833_600,
        1_758_067_200,
        1_761_696_000,
        1_765_324_800,
        1_769_558_400,  # 2026-01-28
        1_773_792_000,
        1_777_420_800,
        1_781_654_400,
        1_785_283_200,
        1_789_516_800,
        1_793_145_600,
    }
)


@dataclass(frozen=True)
class Series:
    """Sorted observations. A decision may use only stamps already past."""

    stamps: tuple[int, ...]
    values: tuple[float, ...]

    def at(self, when: int) -> float:
        """Return the last value stamped at or before ``when``."""
        index = bisect_right(self.stamps, when) - 1
        if index < 0:
            raise ValueError("No observation before the decision")
        return self.values[index]

    def before(self, when: int, steps: int) -> float:
        """Return the value ``steps`` observations before the decision."""
        index = bisect_right(self.stamps, when) - 1 - steps
        if index < 0:
            raise ValueError("Not enough history before the decision")
        return self.values[index]


@dataclass(frozen=True)
class Market:
    """Public series aligned to one decision clock."""

    hsi: Series
    shanghai: Series
    dxy: Series
    tnx: Series
    funding: dict[str, list[tuple[int, float]]]
    basis: dict[str, dict[int, float]]
    open_interest: dict[str, dict[int, float]]


def load_series(path: Path) -> Series:
    """Read a timestamped close series."""
    stamps = []
    values = []
    with path.open(newline="") as source:
        for row in csv.DictReader(source):
            stamps.append(int(float(row["time"])))
            values.append(float(row["close"]))
    return Series(tuple(stamps), tuple(values))


def load_oi(path: Path) -> dict[int, float]:
    """Read one open-interest print per UTC day."""
    rows = {}
    with path.open(newline="") as source:
        for row in csv.DictReader(source):
            year, month, day = (int(part) for part in row["day"].split("-"))
            stamp = _utc(year, month, day)
            rows[stamp] = float(row["open_interest"])
    return rows


def _utc(year: int, month: int, day: int) -> int:
    return int(datetime(year, month, day, tzinfo=UTC).timestamp())


def load_market(signals: Path, funding: Path) -> Market:
    """Load the frozen public inputs."""
    basis = {}
    rates = {}
    interest = {}
    for symbol in LOT_PRECISION:
        pair = f"{symbol}USDT"
        spot = load_days(funding / f"{pair}-spot.csv")
        perp = load_days(funding / f"{pair}-perp.csv")
        basis[symbol] = {
            day: perp[day]["close"] / spot[day]["close"] - 1
            for day in spot
            if day in perp
        }
        rates[symbol] = load_funding(funding / f"{pair}-funding.csv")
        interest[symbol] = load_oi(signals / f"{pair}-oi.csv")
    return Market(
        load_series(signals / "hsi.csv"),
        load_series(signals / "shanghai.csv"),
        load_series(signals / "dxy.csv"),
        load_series(signals / "tnx.csv"),
        rates,
        basis,
        interest,
    )


def allowed(
    name: str,
    bars: list[Bar],
    index: int,
    symbol: str,
    market: Market,
) -> bool:
    """True when every gate in ``name`` allows a long after this close."""
    if name == "mom_28":
        return True
    return all(
        _gate(part, bars, index, symbol, market) for part in name.split("+")
    )


def _gate(
    name: str,
    bars: list[Bar],
    index: int,
    symbol: str,
    market: Market,
) -> bool:
    decision = bars[index].start + DAY
    checks = {
        "hk": lambda: _drop(market.hsi, decision) > -0.02,
        "cn": lambda: _drop(market.shanghai, decision) > -0.02,
        "fed": lambda: bars[index].start not in FOMC,
        "fund": lambda: _funding(market.funding[symbol], bars[index].start)
        <= 0.0005,
        "basis": lambda: market.basis[symbol][bars[index].start] <= 0.002,
        "oi": lambda: _oi_change(market.open_interest[symbol], bars[index])
        <= 0.08,
        "vol": lambda: _vol(bars, index) <= 0.80,
        "dxy": lambda: _rise(market.dxy, decision, 5) <= 0.01,
        "yld": lambda: _rise(market.tnx, decision, 5, ratio=False) <= 0.10,
    }
    check = checks.get(name)
    if check is None:
        raise ValueError(name)
    return check()


def _drop(series: Series, when: int) -> float:
    latest = series.at(when)
    previous = series.before(when, 1)
    return latest / previous - 1


def _rise(
    series: Series, when: int, steps: int, *, ratio: bool = True
) -> float:
    latest = series.at(when)
    previous = series.before(when, steps)
    if ratio:
        return latest / previous - 1
    return latest - previous


def _funding(rows: list[tuple[int, float]], day: int) -> float:
    rates = [rate for stamp, rate in rows if day <= stamp < day + DAY]
    if not rates:
        raise ValueError("Missing funding prints")
    return fmean(rates)


def _oi_change(rows: dict[int, float], bar: Bar) -> float:
    previous = rows[bar.start - DAY]
    return rows[bar.start] / previous - 1


def _vol(bars: list[Bar], index: int) -> float:
    returns = [
        bars[i].close / bars[i - 1].close - 1
        for i in range(index - 19, index + 1)
    ]
    return pstdev(returns) * sqrt(365)


def replay(
    bars: list[Bar],
    name: str,
    symbol: str,
    market: Market,
    lots: Lots,
    start: int,
    end: int,
) -> dict:
    """Trade momentum only while the named gates stay open."""
    costs = policy()
    index = {bar.start: i for i, bar in enumerate(bars)}
    first, last = index[start], index[end - DAY]
    cash, quantity, debit = costs.cash, 0.0, 0.0
    trades = wins = 0
    want = _want(bars, first - 1, name, symbol, market)
    for i in range(first, last + 1):
        bar = bars[i]
        final = i == last
        cash, quantity, debit, trades, wins = _step(
            bar, want, cash, quantity, debit, trades, wins, lots, final
        )
        if not final:
            want = _want(bars, i, name, symbol, market)
    return {"trades": trades, "wins": wins, "net_usdt": cash - costs.cash}


def _want(
    bars: list[Bar],
    index: int,
    name: str,
    symbol: str,
    market: Market,
) -> bool:
    momentum = bars[index].close > bars[index - 28].close
    return momentum and allowed(name, bars, index, symbol, market)


def _step(
    bar: Bar,
    want: bool,
    cash: float,
    quantity: float,
    debit: float,
    trades: int,
    wins: int,
    lots: Lots,
    final: bool,
) -> tuple[float, float, float, int, int]:
    costs = policy()
    if bar.volume and want and quantity == 0 and not final:
        unit = unit_cost(bar.open, costs)
        bought = lots.round_down(cash / unit, bar.open)
        if bought:
            debit = bought * unit
            cash -= debit
            quantity = bought
    elif bar.volume and quantity and (final or not want):
        price = bar.close if final else bar.open
        credit = quantity * proceeds(price, costs)
        cash += credit
        trades += 1
        wins += int(credit > debit)
        quantity = 0.0
        debit = 0.0
    return cash, quantity, debit, trades, wins


def names() -> list[str]:
    """Baseline, each single gate, each pair, and the full mix."""
    found = ["mom_28", *SIGNALS]
    found.extend("+".join(pair) for pair in combinations(SIGNALS, 2))
    found.append("+".join(SIGNALS))
    return found


def score(
    raw: dict[str, list[Bar]],
    market: Market,
    name: str,
    start: int,
    end: int,
) -> dict:
    """Sum the three coin books for one gate set and window."""
    coins = {
        symbol: replay(
            raw[symbol],
            name,
            symbol,
            market,
            Lots(LOT_PRECISION[symbol], 5),
            start,
            end,
        )
        for symbol in LOT_PRECISION
    }
    net = sum(coin["net_usdt"] for coin in coins.values())
    return {
        "rule": name,
        "trades": sum(coin["trades"] for coin in coins.values()),
        "wins": sum(coin["wins"] for coin in coins.values()),
        "net_usdt": net,
        "net_fixed_gbp": net * FX,
    }


def choose(rows: list[dict]) -> dict:
    """Pick the 2023 leader. Later windows are not inputs."""
    eligible = [row for row in rows if row["trades"] >= 3]
    return max(eligible, key=lambda row: (row["net_usdt"], row["trades"]))


def search(raw: dict[str, list[Bar]], market: Market) -> dict:
    """Choose on 2023, then keep the winner only if 2024 beats momentum."""
    table = [score(raw, market, name, *SELECT) for name in names()]
    winner = choose(table)
    baseline = next(row for row in table if row["rule"] == "mom_28")
    confirm = {
        "winner": score(raw, market, winner["rule"], *CONFIRM),
        "mom_28": score(raw, market, "mom_28", *CONFIRM),
    }
    kept = winner["rule"]
    if confirm["winner"]["net_usdt"] <= confirm["mom_28"]["net_usdt"]:
        kept = "mom_28"
    return {
        "selection": table,
        "winner": winner,
        "baseline": baseline,
        "confirm": confirm,
        "kept": kept,
        "later": {
            "kept": score(raw, market, kept, *LATER),
            "mom_28": score(raw, market, "mom_28", *LATER),
        },
    }


def main() -> None:
    """Print the frozen signal-combo report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candles", type=Path, required=True)
    parser.add_argument("--funding", type=Path, required=True)
    parser.add_argument("--signals", type=Path, required=True)
    args = parser.parse_args()
    raw = {
        symbol: load_daily(args.candles / f"{symbol}USDT.csv")
        for symbol in LOT_PRECISION
    }
    report = search(raw, load_market(args.signals, args.funding))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
