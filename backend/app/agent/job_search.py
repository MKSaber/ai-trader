"""Score frozen book jobs, then score half-and-half mixes."""

import argparse
import json
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path

from app.agent.binance import LOT_PRECISION
from app.agent.domain import Bar
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.funding import (
    _perp_buy,
    _perp_sell,
    load_days,
    load_funding,
    replay_coin,
)
from app.agent.trend import DAY, FX, cash_usdt, policy
from app.agent.trend_search import load_daily

SELECT = (1_672_531_200, 1_704_067_200)
CONFIRM = (1_704_067_200, 1_735_689_600)
LATER = (1_735_689_600, 1_796_083_200)
JOBS = ("mom_28", "hedge", "leader", "cut", "weekly", "pair")
BOOK = cash_usdt() * len(LOT_PRECISION)


def names() -> list[str]:
    """Each job alone, then every half-and-half mix."""
    found = list(JOBS)
    found.extend("+".join(pair) for pair in combinations(JOBS, 2))
    return found


def score(raw: dict, market: dict, name: str, start: int, end: int) -> dict:
    """Score one job, or a mix that splits the book in half."""
    parts = name.split("+")
    cash = BOOK / len(parts)
    rows = [_job(raw, market, part, cash, start, end) for part in parts]
    net = sum(row["net_usdt"] for row in rows)
    return {
        "rule": name,
        "trades": sum(row["trades"] for row in rows),
        "net_usdt": net,
        "net_fixed_gbp": net * FX,
    }


def _job(
    raw: dict,
    market: dict,
    name: str,
    cash: float,
    start: int,
    end: int,
) -> dict:
    if name == "hedge":
        return _hedge(market, cash, start, end)
    if name == "leader":
        return _leader(raw, cash, start, end)
    if name == "pair":
        return _pair(raw, market, cash, start, end)
    return _momentum(raw, cash, start, end, name)


def _hedge(market: dict, cash: float, start: int, end: int) -> dict:
    sleeve = cash / len(LOT_PRECISION)
    rows = [
        replay_coin(
            market["spot"][symbol],
            market["perp"][symbol],
            market["funding"][symbol],
            sleeve,
            start,
            end,
            gated=False,
        )
        for symbol in LOT_PRECISION
    ]
    return {
        "trades": sum(row["trades"] for row in rows),
        "net_usdt": sum(row["net_usdt"] for row in rows),
    }


def _momentum(raw: dict, cash: float, start: int, end: int, name: str) -> dict:
    sleeve = cash / len(LOT_PRECISION)
    rows = [
        _sleeve(raw[symbol], symbol, sleeve, start, end, name)
        for symbol in LOT_PRECISION
    ]
    return {
        "trades": sum(row["trades"] for row in rows),
        "net_usdt": sum(row["net_usdt"] for row in rows),
    }


def _sleeve(
    bars: list[Bar],
    symbol: str,
    cash: float,
    start: int,
    end: int,
    name: str,
) -> dict:
    index = {bar.start: i for i, bar in enumerate(bars)}
    first, last = index[start], index[end - DAY]
    lots = Lots(LOT_PRECISION[symbol], 5)
    state = _flat(cash)
    want = bars[first - 1].close > bars[first - 29].close
    peak = cash
    blocked = False
    for i in range(first, last + 1):
        state = _fill(state, bars[i], want, lots, i == last)
        peak, blocked, want = _after(
            bars, i, state, peak, blocked, name, i == last
        )
    return {
        "trades": state["trades"],
        "net_usdt": state["cash"] - cash,
    }


def _flat(cash: float) -> dict:
    return {
        "cash": cash,
        "quantity": 0.0,
        "debit": 0.0,
        "trades": 0,
    }


def _mom_want(bars: list[Bar], index: int, name: str, held: bool) -> bool:
    if name == "weekly" and not _sunday(bars[index].start) and index:
        return held
    return bars[index].close > bars[index - 28].close


def _sunday(stamp: int) -> bool:
    return datetime.fromtimestamp(stamp, UTC).weekday() == 6


def _after(
    bars: list[Bar],
    index: int,
    state: dict,
    peak: float,
    blocked: bool,
    name: str,
    final: bool,
) -> tuple[float, bool, bool]:
    equity = state["cash"]
    if state["quantity"]:
        equity += state["quantity"] * proceeds(bars[index].close, policy())
    peak = max(peak, equity)
    momentum = bars[index].close > bars[index - 28].close
    if name == "cut" and state["quantity"] and equity <= peak * 0.90:
        blocked = True
    if blocked and not momentum:
        blocked = False
    if final:
        return peak, blocked, False
    want = _mom_want(bars, index, name, state["quantity"] > 0)
    if name == "cut":
        want = want and not blocked
    return peak, blocked, want


def _fill(
    state: dict,
    bar: Bar,
    want: bool,
    lots: Lots,
    final: bool,
) -> dict:
    updated = dict(state)
    costs = policy()
    if bar.volume and want and updated["quantity"] == 0 and not final:
        unit = unit_cost(bar.open, costs)
        bought = lots.round_down(updated["cash"] / unit, bar.open)
        if bought:
            updated["debit"] = bought * unit
            updated["cash"] -= updated["debit"]
            updated["quantity"] = bought
    elif bar.volume and updated["quantity"] and (final or not want):
        price = bar.close if final else bar.open
        credit = updated["quantity"] * proceeds(price, costs)
        updated["cash"] += credit
        updated["trades"] += 1
        updated["quantity"] = 0.0
        updated["debit"] = 0.0
    return updated


def _leader(raw: dict, cash: float, start: int, end: int) -> dict:
    stamps = _stamps(raw, start, end)
    state = _flat(cash)
    held = ""
    want = _leader_name(raw, stamps[0] - DAY)
    for offset, stamp in enumerate(stamps):
        final = offset == len(stamps) - 1
        state, held = _switch(state, raw, stamp, held, want, final)
        if not final:
            want = _leader_name(raw, stamp)
    return {"trades": state["trades"], "net_usdt": state["cash"] - cash}


def _stamps(raw: dict, start: int, end: int) -> list[int]:
    stamps = [bar.start for bar in raw["BTC"] if start <= bar.start < end]
    if len(stamps) < 2:
        raise ValueError("Need two aligned job days")
    return stamps


def _close(bars: list[Bar], stamp: int) -> float:
    for bar in bars:
        if bar.start == stamp:
            return bar.close
    raise ValueError("Missing close")


def _open(bars: list[Bar], stamp: int) -> float:
    for bar in bars:
        if bar.start == stamp:
            return bar.open
    raise ValueError("Missing open")


def _return(bars: list[Bar], stamp: int) -> float:
    now = _close(bars, stamp)
    then = _close(bars, stamp - 28 * DAY)
    return now / then - 1


def _rank(raw: dict, stamp: int) -> list[str]:
    scored = [(_return(raw[symbol], stamp), symbol) for symbol in LOT_PRECISION]
    scored.sort()
    return [symbol for _, symbol in scored]


def _leader_name(raw: dict, stamp: int) -> str:
    best = _rank(raw, stamp)[-1]
    if _return(raw[best], stamp) > 0:
        return best
    return ""


def _switch(
    state: dict,
    raw: dict,
    stamp: int,
    held: str,
    want: str,
    final: bool,
) -> tuple[dict, str]:
    target = "" if final else want
    if held and held != target:
        state = _sell_spot(state, raw[held], stamp, final)
        held = ""
    if target and not held:
        state = _buy_spot(state, raw[target], target, stamp)
        held = target if state["quantity"] else ""
    return state, held


def _buy_spot(state: dict, bars: list[Bar], symbol: str, stamp: int) -> dict:
    updated = dict(state)
    price = _open(bars, stamp)
    unit = unit_cost(price, policy())
    bought = Lots(LOT_PRECISION[symbol], 5).round_down(
        updated["cash"] / unit, price
    )
    if bought:
        updated["debit"] = bought * unit
        updated["cash"] -= updated["debit"]
        updated["quantity"] = bought
    return updated


def _sell_spot(state: dict, bars: list[Bar], stamp: int, final: bool) -> dict:
    updated = dict(state)
    price = _close(bars, stamp) if final else _open(bars, stamp)
    updated["cash"] += updated["quantity"] * proceeds(price, policy())
    updated["trades"] += 1
    updated["quantity"] = 0.0
    updated["debit"] = 0.0
    return updated


def _pair(raw: dict, market: dict, cash: float, start: int, end: int) -> dict:
    stamps = _stamps(raw, start, end)
    state = {"cash": cash, "long": "", "short": "", "qty_l": 0.0, "qty_s": 0.0}
    trades = 0
    want = _pair_want(raw, stamps[0] - DAY)
    for offset, stamp in enumerate(stamps):
        final = offset == len(stamps) - 1
        target = ("", "") if final else want
        state, trades = _pair_step(
            state, raw, market, stamp, target, final, trades
        )
        if state["short"] and not final:
            state["cash"] += _pair_funding(market, state, stamp)
        if not final:
            want = _pair_want(raw, stamp)
    return {"trades": trades, "net_usdt": state["cash"] - cash}


def _pair_want(raw: dict, stamp: int) -> tuple[str, str]:
    ranked = _rank(raw, stamp)
    if ranked[0] == ranked[-1]:
        return "", ""
    return ranked[-1], ranked[0]


def _pair_step(
    state: dict,
    raw: dict,
    market: dict,
    stamp: int,
    target: tuple[str, str],
    final: bool,
    trades: int,
) -> tuple[dict, int]:
    if (state["long"], state["short"]) == target:
        return state, trades
    if state["long"]:
        state = _close_pair(state, raw, market, stamp, final)
        trades += 1
    if target[0]:
        state = _open_pair(state, raw, market, stamp, target)
    return state, trades


def _open_pair(
    state: dict,
    raw: dict,
    market: dict,
    stamp: int,
    target: tuple[str, str],
) -> dict:
    half = state["cash"] / 2
    long_px = _open(raw[target[0]], stamp)
    short_px = market["perp"][target[1]][stamp]["open"]
    qty_l = half / unit_cost(long_px, policy())
    qty_s = half / short_px
    cash = state["cash"] - qty_l * unit_cost(long_px, policy())
    cash += qty_s * _perp_sell(short_px)
    return {
        "cash": cash,
        "long": target[0],
        "short": target[1],
        "qty_l": qty_l,
        "qty_s": qty_s,
    }


def _close_pair(
    state: dict,
    raw: dict,
    market: dict,
    stamp: int,
    final: bool,
) -> dict:
    long_px = (
        _close(raw[state["long"]], stamp)
        if final
        else _open(raw[state["long"]], stamp)
    )
    short_bar = market["perp"][state["short"]][stamp]
    short_px = short_bar["close"] if final else short_bar["open"]
    cash = state["cash"]
    cash += state["qty_l"] * proceeds(long_px, policy())
    cash -= state["qty_s"] * _perp_buy(short_px)
    return {
        "cash": cash,
        "long": "",
        "short": "",
        "qty_l": 0.0,
        "qty_s": 0.0,
    }


def _pair_funding(market: dict, state: dict, stamp: int) -> float:
    mark = market["spot"][state["short"]][stamp]["open"]
    return sum(
        state["qty_s"] * mark * rate
        for when, rate in market["funding"][state["short"]]
        if stamp <= when < stamp + DAY
    )


def load_market(root: Path) -> dict:
    """Load spot, perpetual and funding archives for the hedge and pair."""
    market = {"spot": {}, "perp": {}, "funding": {}}
    for symbol in LOT_PRECISION:
        pair = f"{symbol}USDT"
        market["spot"][symbol] = load_days(root / f"{pair}-spot.csv")
        market["perp"][symbol] = load_days(root / f"{pair}-perp.csv")
        market["funding"][symbol] = load_funding(root / f"{pair}-funding.csv")
    return market


def choose(rows: list[dict]) -> dict:
    """Pick the 2023 leader. Later windows are not inputs."""
    return max(rows, key=lambda row: (row["net_usdt"], row["trades"]))


def search(raw: dict, market: dict) -> dict:
    """Choose on 2023, then keep a winner only if 2024 beats momentum."""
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
    singles = [row for row in table if "+" not in row["rule"]]
    mixes = [row for row in table if "+" in row["rule"]]
    return {
        "selection": table,
        "singles": singles,
        "mixes": mixes,
        "winner": winner,
        "baseline": baseline,
        "confirm": confirm,
        "kept": kept,
        "later": {
            "kept": score(raw, market, kept, *LATER),
            "mom_28": score(raw, market, "mom_28", *LATER),
            "winner": score(raw, market, winner["rule"], *LATER),
        },
    }


def main() -> None:
    """Print the frozen book-job report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candles", type=Path, required=True)
    parser.add_argument("--funding", type=Path, required=True)
    args = parser.parse_args()
    raw = {
        symbol: load_daily(args.candles / f"{symbol}USDT.csv")
        for symbol in LOT_PRECISION
    }
    report = search(raw, load_market(args.funding))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
