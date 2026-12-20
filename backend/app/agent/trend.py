"""Daily long-only trend rules. The close decides; the next open fills."""

from dataclasses import dataclass
from statistics import fmean

from app.agent.binance import LOT_PRECISION
from app.agent.domain import Bar, Policy
from app.agent.execution import Lots, proceeds, unit_cost

DAY = 86_400
FX = 0.747
CASH_GBP = 5000.0


@dataclass(frozen=True)
class Rule:
    """One frozen daily rule. Buy-and-hold is a benchmark, not a candidate."""

    name: str
    kind: str
    length: int = 0
    exit_length: int = 0


RULES = (
    Rule("buy_hold", "hold"),
    Rule("sma_20", "sma", 20),
    Rule("sma_50", "sma", 50),
    Rule("sma_100", "sma", 100),
    Rule("sma_200", "sma", 200),
    Rule("mom_20", "mom", 20),
    Rule("mom_28", "mom", 28),
    Rule("mom_65", "mom", 65),
    Rule("donchian_20", "donchian", 20, 10),
    Rule("donchian_55", "donchian", 55, 20),
    Rule("dual_ma", "dual", 50, 200),
)


def cash_usdt() -> float:
    """Split £5,000 equally at the fixed research exchange rate."""
    return CASH_GBP / FX / len(LOT_PRECISION)


def policy() -> Policy:
    """Daily clock with the same Binance spot costs as the candle replay."""
    return Policy(interval=1440, cash=cash_usdt(), commission_bps=10)


def _sma(bars: list[Bar], index: int, length: int) -> float:
    window = bars[index - length + 1 : index + 1]
    return fmean(bar.close for bar in window)


def _vote(bars: list[Bar], index: int) -> bool:
    votes = (
        bars[index].close > bars[index - 20].close,
        bars[index].close > bars[index - 28].close,
        bars[index].close > _sma(bars, index, 50),
    )
    return sum(votes) >= 2


def _confirmed(bars: list[Bar], index: int, rule: Rule) -> bool:
    close = bars[index].close
    return close > bars[index - rule.length].close and close > _sma(
        bars, index, rule.exit_length
    )


def want_long(bars: list[Bar], index: int, rule: Rule, long: bool) -> bool:
    """Return the position desired after this close, using no later bar."""
    if rule.kind == "hold":
        return True
    if index < max(rule.length, rule.exit_length, 1):
        return False
    checks = {
        "sma": lambda: bars[index].close > _sma(bars, index, rule.length),
        "mom": lambda: bars[index].close > bars[index - rule.length].close,
        "dual": lambda: _sma(bars, index, rule.length)
        > _sma(bars, index, rule.exit_length),
        "confirm": lambda: _confirmed(bars, index, rule),
        "vote": lambda: _vote(bars, index),
    }
    check = checks.get(rule.kind)
    if check is None:
        return _donchian(bars, index, rule, long)
    return check()


def _donchian(bars: list[Bar], index: int, rule: Rule, long: bool) -> bool:
    """Break the prior channel. Today's high and low do not set the channel."""
    ceiling = max(bar.high for bar in bars[index - rule.length : index])
    floor = min(bar.low for bar in bars[index - rule.exit_length : index])
    if long:
        return bars[index].close >= floor
    return bars[index].close > ceiling


def _buy(
    cash: float, price: float, lots: Lots, costs: Policy
) -> tuple[float, float]:
    debit = unit_cost(price, costs)
    quantity = lots.round_down(cash / debit, price)
    if quantity <= 0:
        return cash, 0.0
    return cash - quantity * debit, quantity


def replay_rule(
    bars: list[Bar],
    rule: Rule,
    lots: Lots,
    start: int,
    end: int,
    step: int = DAY,
) -> dict:
    """Trade one coin from start inclusive to end exclusive."""
    costs = policy()
    index = {bar.start: i for i, bar in enumerate(bars)}
    if start not in index or end - step not in index or index[start] < 1:
        raise ValueError("Trend window is outside the candle series")
    first = index[start]
    last = index[end - step]
    cash = costs.cash
    quantity = 0.0
    debit = 0.0
    trades = wins = 0
    peak = cash
    worst = 0.0
    desire = want_long(bars, first - 1, rule, False)
    for i in range(first, last + 1):
        bar = bars[i]
        cash, quantity, debit, trades, wins = _rebalance(
            bar,
            desire,
            cash,
            quantity,
            debit,
            trades,
            wins,
            lots,
            costs,
            i == last,
        )
        equity = cash + quantity * proceeds(bar.close, costs)
        peak = max(peak, equity)
        worst = max(worst, (peak - equity) / peak)
        if i < last:
            desire = want_long(bars, i, rule, quantity > 0)
    return {
        "trades": trades,
        "wins": wins,
        "net_usdt": cash - costs.cash,
        "drawdown_pct": 100 * worst,
    }


def _rebalance(
    bar: Bar,
    desire: bool,
    cash: float,
    quantity: float,
    debit: float,
    trades: int,
    wins: int,
    lots: Lots,
    costs: Policy,
    final: bool,
) -> tuple[float, float, float, int, int]:
    """Fill at the open, then close any remainder on the final bar."""
    if bar.volume and desire and quantity == 0 and not final:
        before = cash
        cash, quantity = _buy(cash, bar.open, lots, costs)
        debit = before - cash if quantity else 0.0
    elif bar.volume and quantity and (final or not desire):
        price = bar.close if final else bar.open
        credit = quantity * proceeds(price, costs)
        cash += credit
        trades += 1
        wins += int(credit > debit)
        quantity = 0.0
    return cash, quantity, debit, trades, wins
