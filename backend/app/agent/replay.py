"""Chronological replay of independent rule and learned paper accounts."""

from collections import Counter
from dataclasses import dataclass, field
from statistics import fmean

from app.agent.domain import Bar, Book, Policy, Position, Signal, Trade
from app.agent.execution import (
    Lots,
    bar_exit,
    buy,
    mark,
    next_stop,
    proceeds,
    sell,
    unit_cost,
)
from app.agent.model import Trainer, outcome, train
from app.agent.signals import LOOKBACK, observe, validate_series
from app.agent.strategy import decide

REFIT_BARS = 96
TRAIN_BARS = 720


@dataclass
class Run:
    """Only this driver mutates replay statistics; the ledger is immutable."""

    book: Book
    reasons: Counter[str] = field(default_factory=Counter)
    trades: list[Trade] = field(default_factory=list)
    squared_errors: list[float] = field(default_factory=list)
    lots: Lots | None = None
    trailing: bool = False
    distance: float | None = None

    def ratchet(self, position: Position, bar: Bar) -> None:
        """Change protection for the next bar only, keeping initial risk."""
        stop = next_stop(position.stop, position.entry, self.distance, bar)
        if stop > position.stop:
            updated = position.model_copy(update={"stop": stop})
            self.book = self.book.model_copy(update={"position": updated})

    def evaluate(
        self,
        signal: Signal,
        future: list[Bar],
        probability: float,
        policy: Policy,
    ) -> None:
        """Keep realised outcomes away from the scorer and ledger."""
        net = outcome(signal, future, policy, trailing=self.trailing)
        if net is not None:
            self.squared_errors.append((probability - float(net > 0)) ** 2)

    def report(self, policy: Policy) -> dict:
        """Separate predictive calibration from actual filled profits."""
        if self.book.position:
            raise ValueError("Unresolved position: no executable final print")
        wins = sum(t.net_gbp > 0 for t in self.trades)
        return {
            "trades": len(self.trades),
            "win_rate": wins / len(self.trades) if self.trades else None,
            "net_gbp": round(self.book.cash - policy.cash, 2),
            "drawdown_pct": 100 * self.book.worst_drawdown,
            "halted": self.book.halted,
            "decisions": dict(self.reasons),
            "scored_outcomes": len(self.squared_errors),
            "brier": fmean(self.squared_errors)
            if self.squared_errors
            else None,
            "ledger": [t.model_dump() for t in self.trades],
        }


def _manage(run: Run, position: Position, bar: Bar, policy: Policy) -> None:
    end = bar.start + policy.seconds
    if end == bar.session_end and not bar.volume:
        raise ValueError("No executable print for session liquidation")
    fill = bar_exit(
        position.stop, position.target, bar, end >= position.expires
    )
    if not fill:
        value = position.quantity * proceeds(bar.close, policy)
        run.book = mark(run.book, run.book.cash + value, policy)
        if not run.book.halted or not bar.volume:
            run.ratchet(position, bar)
            return
        fill = "drawdown_halt", bar.close
    reason, price = fill
    # Timestamp denotes the end of the exit bar, not tick-level precision.
    run.book, trade = sell(run.book, price, end, reason, policy)
    run.trades.append(trade)


def advance(
    run: Run,
    bar: Bar,
    policy: Policy,
    *,
    enter: bool,
    signal: Signal,
) -> None:
    """Execute at the next open before testing protection for that bar."""
    if enter:
        if bar.volume:
            run.book = buy(
                run.book, signal, bar.open, bar.start, policy, lots=run.lots
            )
            if run.trailing:
                run.distance = bar.open - signal.stop
        if not run.book.position:
            run.reasons["unfilled"] += 1
    if run.book.position:
        _manage(run, run.book.position, bar, policy)


def _passive(bars: list[Bar], policy: Policy) -> float | None:
    """Same notional cap, no leverage; a reference, not a risk-matched book."""
    if not bars[0].volume or not bars[-1].volume:
        return None
    debit = unit_cost(bars[0].open, policy)
    quantity = policy.cash * policy.position_fraction / debit
    if policy.asset == "equity":
        quantity = int(quantity)
    return round(quantity * (proceeds(bars[-1].close, policy) - debit), 2)


def replay(
    bars: list[Bar],
    policy: Policy,
    *,
    warmup: int = 360,
    trainer: Trainer = train,
    lots: Lots | None = None,
) -> dict:
    """Decide at close, execute no earlier than the following open."""
    validate_series(bars, policy)
    if not LOOKBACK <= warmup < len(bars) - policy.horizon:
        raise ValueError("Need warmup plus a complete holdout horizon")
    runs = {
        name: Run(Book(cash=policy.cash, peak=policy.cash), lots=lots)
        for name in ("rules", "model")
    }
    scorer = None
    for i in range(warmup, len(bars) - 1):
        if (i - warmup) % REFIT_BARS == 0:
            scorer = trainer(bars[max(0, i + 1 - TRAIN_BARS) : i + 1], policy)
        signal = observe(bars, i)
        for name, run in runs.items():
            if i + policy.horizon >= len(bars):
                advance(run, bars[i + 1], policy, enter=False, signal=signal)
                continue
            choice = decide(
                run.book, signal, policy, scorer, baseline=name == "rules"
            )
            run.reasons[choice.reason] += 1
            advance(
                run,
                bars[i + 1],
                policy,
                enter=choice.reason == "enter",
                signal=signal,
            )
            if choice.forecast:
                run.evaluate(
                    signal,
                    bars[i + 1 : i + 1 + policy.horizon],
                    choice.forecast.win_probability,
                    policy,
                )
    return {
        "first_test_open": bars[warmup + 1].start,
        "end": bars[-1].start + policy.seconds,
        "bars": len(bars),
        "cash_net_gbp": 0,
        "passive_net_gbp": _passive(bars[warmup + 1 :], policy),
        **{name: run.report(policy) for name, run in runs.items()},
    }
