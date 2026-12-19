"""A signal may request entry; only the paper ledger may allocate funds."""

from dataclasses import dataclass
from math import isfinite

from app.agent.domain import Book, Forecast, Policy, Scorer, Signal
from app.agent.execution import entry_guard


@dataclass(frozen=True)
class Decision:
    """Explain both accepted and rejected opportunities."""

    reason: str
    forecast: Forecast | None = None


def _ineligible(book: Book, signal: Signal, policy: Policy) -> str | None:
    if book.halted:
        return "drawdown_halt"
    if book.position:
        return "already_long"
    if not signal.setup:
        return "no_setup"
    end = signal.bar.session_end
    deadline = signal.bar.start + (policy.horizon + 1) * policy.seconds
    if end and deadline > end:
        return "session_cutoff"
    return entry_guard(signal, signal.bar.close, policy)


def decide(
    book: Book,
    signal: Signal,
    policy: Policy,
    scorer: Scorer | None,
    *,
    baseline: bool = False,
) -> Decision:
    """Apply identical eligibility filters to the model and rule control."""
    rejection = _ineligible(book, signal, policy)
    if rejection:
        return Decision(rejection)
    if baseline:
        return Decision("enter")
    if scorer is None:
        return Decision("insufficient_training")
    estimate = scorer.predict(signal)
    if not isfinite(estimate.net_bps) or not 0 <= estimate.win_probability <= 1:
        return Decision("invalid_forecast")
    if estimate.net_bps <= policy.min_edge_bps:
        return Decision("insufficient_edge", estimate)
    return Decision("enter", estimate)
