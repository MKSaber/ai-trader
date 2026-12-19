"""Long-only paper ledger. No exchange, model or data access."""

from dataclasses import dataclass
from math import floor, isfinite

from app.agent.domain import Bar, Book, Policy, Position, Signal, Trade


@dataclass(frozen=True)
class Lots:
    """Fractional quantity grid and minimum purchase in the book currency."""

    precision: int
    minimum: float

    def round_down(self, quantity: float, price: float) -> float:
        """Never round a small order up to the venue minimum."""
        scale = 10**self.precision
        units = floor(quantity * scale) / scale
        return units if units * price >= self.minimum else 0.0


def next_stop(
    stop: float, entry: float, distance: float | None, bar: Bar
) -> float:
    """Ratchet after a one-risk-unit close, never within the triggering bar."""
    if not distance or not bar.volume or bar.close < entry + distance:
        return stop
    return max(stop, bar.close - distance)


def unit_cost(price: float, policy: Policy, *, quoted: bool = False) -> float:
    """All-in purchase debit. A real ask already includes the spread."""
    friction = policy.slippage_bps + (0 if quoted else policy.spread_bps / 2)
    fees = policy.commission_bps + policy.purchase_tax_bps
    return price * (1 + friction / 10_000) * (1 + fees / 10_000)


def proceeds(price: float, policy: Policy, *, quoted: bool = False) -> float:
    """Net proceeds per unit. Never subtract an observed spread twice."""
    friction = policy.slippage_bps + (0 if quoted else policy.spread_bps / 2)
    return (
        price * (1 - friction / 10_000) * (1 - policy.commission_bps / 10_000)
    )


def entry_guard(
    signal: Signal, price: float, policy: Policy, *, quoted: bool = False
) -> str | None:
    """Recheck the remaining reward at the price actually available."""
    if not 0 < signal.stop < price < signal.target:
        return "outside_bracket"
    debit = unit_cost(price, policy, quoted=quoted)
    if proceeds(signal.target, policy, quoted=quoted) <= debit:
        return "costs_exceed_target"
    return None


def buy(
    book: Book,
    signal: Signal,
    price: float,
    now: int,
    policy: Policy,
    *,
    ask_size: float | None = None,
    lots: Lots | None = None,
) -> Book:
    """Reserve cash once, sizing against fees, stop loss and available size."""
    if book.halted or book.position or not signal.setup:
        return book
    quoted = ask_size is not None
    if entry_guard(signal, price, policy, quoted=quoted):
        return book
    if now < signal.bar.start + policy.seconds:
        return book
    debit = unit_cost(price, policy, quoted=quoted)
    risk = debit - proceeds(signal.stop, policy, quoted=quoted)
    quantity = min(
        book.cash * policy.position_fraction / debit,
        book.cash * policy.risk_fraction / risk,
        ask_size if ask_size is not None else float("inf"),
    )
    if policy.asset == "equity":
        quantity = floor(quantity)
    elif lots:
        quantity = lots.round_down(quantity, price)
    if quantity <= 0:
        return book
    position = Position(
        opened=now,
        expires=now + policy.horizon * policy.seconds,
        quantity=quantity,
        entry=price,
        debit=quantity * debit,
        stop=signal.stop,
        target=signal.target,
        setup=signal.setup,
    )
    return book.model_copy(
        update={
            "cash": max(0, book.cash - position.debit),
            "position": position,
        }
    )


def mark(book: Book, equity: float, policy: Policy) -> Book:
    """Latch a halt on liquidation-value drawdown, including unrealised loss."""
    if not isfinite(equity) or equity < 0:
        raise ValueError("Invalid equity")
    peak = max(book.peak, equity)
    drawdown = max(book.worst_drawdown, (peak - equity) / peak)
    return book.model_copy(
        update={
            "peak": peak,
            "worst_drawdown": drawdown,
            "halted": book.halted or drawdown >= policy.max_drawdown,
        }
    )


def sell(
    book: Book,
    price: float,
    now: int,
    reason: str,
    policy: Policy,
    *,
    quoted: bool = False,
) -> tuple[Book, Trade]:
    """Close the whole position, recording the actual net cash difference."""
    position = book.position
    if (
        not position
        or now < position.opened
        or not isfinite(price)
        or price <= 0
    ):
        raise ValueError("Invalid paper sale")
    credit = proceeds(price, policy, quoted=quoted) * position.quantity
    trade = Trade(
        position=position,
        exited=now,
        price=price,
        reason=reason,
        net_gbp=credit - position.debit,
    )
    cash = book.cash + credit
    closed = book.model_copy(
        update={"cash": cash, "position": None, "pending_exit": None}
    )
    return mark(closed, cash, policy), trade


def bar_exit(
    stop: float, target: float, bar: Bar, expired: bool
) -> tuple[str, float] | None:
    """Open precedes intrabar touches. Resolve unknown path against the long."""
    if bar.volume == 0:
        return None
    if bar.open <= stop:
        return "gap_stop", bar.open
    if bar.open >= target:
        return "target", target
    if bar.low <= stop:
        return ("ambiguous_stop" if bar.high >= target else "stop"), stop
    if bar.high >= target:
        return "target", target
    if expired:
        return "timeout", bar.close
    return None
