"""Paper funding hedge: long spot, short perpetual, funding settled."""

import csv
from pathlib import Path

from app.agent.domain import Policy
from app.agent.execution import proceeds, unit_cost

SPOT = Policy(commission_bps=10)
PERP_FEE = 0.0005
PERP_SLIP = 0.0005


def utc_seconds(stamp: int) -> int:
    """Turn a millisecond or microsecond archive stamp into UTC seconds."""
    if stamp >= 10**14:
        return stamp // 1_000_000
    if stamp >= 10**11:
        return stamp // 1000
    return stamp


def load_days(path: Path) -> dict[int, dict[str, float]]:
    """Read daily opens and closes keyed by UTC start."""
    days = {}
    with path.open(newline="") as source:
        for row in csv.reader(source):
            start = utc_seconds(int(row[0]))
            days[start] = {"open": float(row[1]), "close": float(row[4])}
    return days


def load_funding(path: Path) -> list[tuple[int, float]]:
    """Read funding timestamps and rates."""
    rows = []
    with path.open(newline="") as source:
        for row in csv.reader(source):
            rows.append((utc_seconds(int(row[0])), float(row[2])))
    return rows


def _perp_buy(price: float) -> float:
    return price * (1 + PERP_SLIP) * (1 + PERP_FEE)


def _perp_sell(price: float) -> float:
    return price * (1 - PERP_SLIP) * (1 - PERP_FEE)


def _prior_mean(funding: list[tuple[int, float]], day: int) -> float | None:
    rates = [rate for stamp, rate in funding if day - 86_400 <= stamp < day]
    if not rates:
        return None
    return sum(rates) / len(rates)


def replay_coin(
    spot: dict[int, dict[str, float]],
    perp: dict[int, dict[str, float]],
    funding: list[tuple[int, float]],
    cash: float,
    start: int,
    end: int,
    *,
    gated: bool,
) -> dict:
    """Hold the hedge in [start, end). Gated mode uses yesterday's funding."""
    days = [day for day in sorted(spot) if start <= day < end and day in perp]
    if len(days) < 2:
        raise ValueError("Need two aligned hedge days")
    equity = cash
    quantity = 0.0
    trades = 0
    funding_pnl = 0.0
    for index, day in enumerate(days):
        want = True
        if gated:
            mean = _prior_mean(funding, day)
            want = mean is not None and mean > 0
        final = index == len(days) - 1
        equity, quantity, trades = _rebalance(
            equity,
            quantity,
            want and not final,
            spot[day]["open"],
            perp[day]["open"],
            trades,
        )
        if quantity:
            paid = _funding_on(funding, day, quantity, spot[day]["open"])
            equity += paid
            funding_pnl += paid
        if final and quantity:
            equity, quantity, trades = _rebalance(
                equity,
                quantity,
                False,
                spot[day]["close"],
                perp[day]["close"],
                trades,
            )
    return {
        "trades": trades,
        "funding_usdt": funding_pnl,
        "net_usdt": equity - cash,
    }


def _funding_on(
    funding: list[tuple[int, float]], day: int, quantity: float, mark: float
) -> float:
    return sum(
        quantity * mark * rate
        for stamp, rate in funding
        if day <= stamp < day + 86_400
    )


def _rebalance(
    equity: float,
    quantity: float,
    want: bool,
    spot: float,
    perp: float,
    trades: int,
) -> tuple[float, float, int]:
    if want and quantity == 0:
        unit = unit_cost(spot, SPOT)
        quantity = equity / unit
        # The short credit stays in the account as collateral.
        equity = equity - quantity * unit + quantity * _perp_sell(perp)
        return equity, quantity, trades
    if quantity and not want:
        credit = quantity * proceeds(spot, SPOT)
        debit = quantity * _perp_buy(perp)
        equity = equity + credit - debit
        return equity, 0.0, trades + 1
    return equity, quantity, trades
