"""Forward-only paper fills at sampled quotes, never historical bar touches."""

from app.agent.domain import (
    Book,
    Policy,
    Position,
    Quote,
    Record,
    Signal,
    Trade,
)
from app.agent.execution import buy, mark, proceeds, sell
from app.agent.strategy import Decision

ENTRY_WINDOW = 120


class Event(Record):
    """Auditable transition committed together with the resulting balance."""

    book: Book
    action: str
    snapshot: Quote | None = None
    trade: Trade | None = None
    setup: str | None = None
    forecast_bps: float | None = None


def _validate(snapshot: Quote, now: int) -> None:
    if not 0 <= now - snapshot.timestamp <= 10:
        raise ValueError("Stale or future quote")


def _attempt(
    book: Book, signal: Signal, snapshot: Quote, now: int, policy: Policy
) -> tuple[Book, str]:
    _validate(snapshot, now)
    closed = signal.bar.start + policy.seconds
    if snapshot.timestamp < closed or now - closed > ENTRY_WINDOW:
        return book, "late_quote"
    if (snapshot.ask / snapshot.bid - 1) * 10_000 > policy.max_spread_bps:
        return book, "wide_spread"
    if snapshot.bid <= signal.stop or snapshot.imbalance < -0.8:
        return book, "weak_bid"
    filled = buy(
        book, signal, snapshot.ask, now, policy, ask_size=snapshot.ask_size
    )
    return filled, "paper_buy" if filled.position else "unfilled"


def consider(
    book: Book,
    signal: Signal,
    decision: Decision,
    snapshot: Quote | None,
    now: int,
    policy: Policy,
) -> Event:
    """Consider each completed bar at most once, even if rejected."""
    closed = signal.bar.start + policy.seconds
    if book.position or closed <= book.last_signal or now < closed:
        raise ValueError("Not a fresh flat-account decision")
    book = book.model_copy(update={"last_signal": closed})
    action = decision.reason
    if action == "enter":
        if snapshot is None:
            raise ValueError("Missing execution quote")
        book, action = _attempt(book, signal, snapshot, now, policy)
    return Event(
        book=book,
        action=action,
        snapshot=snapshot,
        setup=signal.setup,
        forecast_bps=decision.forecast.net_bps if decision.forecast else None,
    )


def _exit_reason(
    position: Position, book: Book, bid: float, now: int
) -> str | None:
    if book.pending_exit:
        return book.pending_exit
    if book.halted:
        return "drawdown_halt"
    if bid <= position.stop:
        return "stop"
    if bid >= position.target:
        return "target"
    if now >= position.expires:
        return "timeout"
    return None


def manage(book: Book, snapshot: Quote, now: int, policy: Policy) -> Event:
    """Manage existing risk even when signals or training are unavailable."""
    _validate(snapshot, now)
    position = book.position
    if not position or snapshot.timestamp < position.opened:
        raise ValueError("No position at quote time")
    credit = position.quantity * proceeds(snapshot.bid, policy, quoted=True)
    book = mark(book, book.cash + credit, policy)
    reason = _exit_reason(position, book, snapshot.bid, now)
    if not reason:
        return Event(book=book, action="hold", snapshot=snapshot)
    if snapshot.bid_size < position.quantity:
        # Do not invent deeper liquidity or forget a stop after a rebound.
        pending = book.model_copy(update={"pending_exit": reason})
        return Event(book=pending, action="thin_bid", snapshot=snapshot)
    closed, trade = sell(book, snapshot.bid, now, reason, policy, quoted=True)
    closed = closed.model_copy(update={"last_signal": now})
    return Event(
        book=closed, action="paper_sell", snapshot=snapshot, trade=trade
    )
