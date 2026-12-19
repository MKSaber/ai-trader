"""Causal feature, calibration, coin selection and execution checks."""

from dataclasses import replace

import pytest

from app.agent.binance import Market
from app.agent.challenger import (
    CALIBRATE,
    DAY,
    REFIT,
    Sample,
    challenge,
    context,
    fit_model,
    history_length,
    settled,
    split,
)
from app.agent.domain import Bar, Book, Policy, Signal
from app.agent.execution import Lots, next_stop
from app.agent.model import outcome
from app.agent.replay import Run, advance

POLICY = Policy(commission_bps=10)
LOTS = Lots(3, 5)


def _bar(index: int, **changes: float) -> Bar:
    values = dict(open=100, high=101, low=99, close=100, volume=100)
    return Bar(start=index * 900, **(values | changes))


def test_bearish_rebound_and_fast_confirmation() -> None:
    """The same reclaim needs both a supportive regime and confirmation."""
    bars = [_bar(i) for i in range(DAY + 1)]
    bars[-1] = _bar(DAY, low=97, close=100.5)
    market = Market(bars, [0.01] * len(bars))
    signal, rejection = context(market, DAY)
    assert signal.setup == "reclaim" and rejection is None
    market.fast[-1] = -0.01
    assert context(market, DAY)[1] == "unconfirmed"
    market.fast[-1] = 0.01
    bars[0] = _bar(0, close=101)
    bars[DAY - 16] = _bar(DAY - 16, close=101)
    assert context(market, DAY)[1] == "bearish_regime"


def test_purge_both_label_boundaries() -> None:
    """No fit exit touches calibration and no calibration exit follows now."""
    close = history_length(POLICY) - 1
    rows = [Sample(i, (0,), 1) for i in range(close + 100)]
    fit, calibration = split(rows, close, POLICY.horizon)
    assert fit[0].index == DAY
    assert fit[-1].index + POLICY.horizon == calibration[0].index - 1
    assert len(calibration) == CALIBRATE
    assert calibration[-1].index + POLICY.horizon == close


def test_wider_training_control_never_weakens_entry_rules() -> None:
    """Allow more historical labels but keep rejecting live downtrends."""
    market = _planted_market()
    market.fast[:] = [-0.01] * len(market.bars)
    report = challenge(market, POLICY, LOTS, confirmed_only=False)
    assert all(row["fit"] > 100 for row in report["refits"])
    assert report["decisions"]["unconfirmed"] > 0
    assert report["trades"] == 0
    assert report["win_rate"] is None


def test_bad_recent_selection_pauses_coin() -> None:
    """Reverse just the held-out relationship to disable the same forest."""
    fit = [Sample(i, (i % 2,), 100 if i % 2 else -100) for i in range(200)]
    recent = [replace(r, index=r.index + 210) for r in fit]
    assert fit_model(fit, recent[:10]) is None
    good = fit_model(fit, recent)
    bad = fit_model(fit, [replace(r, net=-r.net) for r in recent])
    assert good and good.enabled
    assert bad and not bad.enabled
    signal = Signal(_bar(420), (1,), "breakout", 98, None, 97, 106)
    assert bad.predict(signal).win_probability < 0.5
    assert bad.predict(signal).net_bps < good.predict(signal).net_bps < 100


def test_trail_next_bar_only_and_label_parity() -> None:
    """A prior low cannot trigger a new stop; a later gap can."""
    policy = Policy(horizon=2, commission_bps=10)
    run = Run(Book(cash=1000, peak=1000), lots=LOTS, trailing=True)
    signal = Signal(_bar(0), (), "breakout", 98, None, 98, 106)
    first = _bar(1, high=105, close=104)
    last = _bar(2, open=101, high=103)
    advance(run, first, policy, enter=True, signal=signal)
    position = run.book.position
    assert position and position.stop == 102
    assert next_stop(102, 100, 2, _bar(2)) == 102
    advance(run, last, policy, enter=False, signal=signal)
    (trade,) = run.trades
    assert trade.reason == "gap_stop" and trade.price == 101
    label = outcome(signal, [first, last], policy, trailing=True)
    assert label == pytest.approx(trade.net_gbp / position.debit * 10_000)


def _planted_market() -> Market:
    """Create separable profitable and losing breakouts every 21 bars."""
    count = history_length(POLICY) + REFIT + DAY
    bars = [_bar(i) for i in range(count)]
    for i in range(0, count - 1, 21):
        win = i % 42 == 0
        bars[i] = _bar(i, high=102, close=102, volume=500 if win else 250)
        bars[i + 1] = (
            _bar(i + 1, open=102, high=110, low=102, close=108)
            if win
            else _bar(i + 1, open=102, high=102, low=95)
        )
    return Market(bars, [0.01] * count)


def test_walk_forward_refits_and_causal_prefix() -> None:
    """Exercise real forests and calibration without exchange access."""
    market = _planted_market()
    report = challenge(market, POLICY, LOTS)
    assert len(report["refits"]) == 2
    assert report["trades"] > 5 and report["net_gbp"] > 0
    cutoff = history_length(POLICY) + REFIT - 1
    rows = settled(market, POLICY, DAY, cutoff)
    for i in range(cutoff + 1, len(market.bars)):
        market.bars[i] = _bar(i, low=1, high=999)
        market.fast[i] = -0.1
    assert rows == settled(market, POLICY, DAY, cutoff)
    changed = challenge(market, POLICY, LOTS)
    assert report["refits"] == changed["refits"]
    before = [t for t in report["ledger"] if t["exited"] <= (cutoff + 1) * 900]
    assert before and changed["ledger"][: len(before)] == before
