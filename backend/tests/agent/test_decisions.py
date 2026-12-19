"""Signal causality, defensive inputs, risk limits and unit accounting."""

from dataclasses import replace
from math import nan

import pytest

from app.agent.domain import Bar, Book, Forecast, Policy, Signal
from app.agent.execution import bar_exit, buy, mark, proceeds, sell, unit_cost
from app.agent.model import outcome
from app.agent.signals import observe, validate_series
from app.agent.strategy import decide

POLICY = Policy()
CASH = Book(cash=20_000, peak=20_000)


def _bar(i: int, **changes: float) -> Bar:
    values = dict(open=100, high=101, low=99, close=100, volume=100)
    return Bar(start=i * POLICY.seconds, **(values | changes))


def _candidate() -> Signal:
    bars = [_bar(i) for i in range(48)]
    bars.append(_bar(48, high=103, close=102, volume=180))
    return observe(bars, 48)


class _Fixed:
    def __init__(self, edge: float) -> None:
        self.edge = edge

    def predict(self, signal: Signal) -> Forecast:
        return Forecast(self.edge, 0.7)


def test_prior_resistance_caps_target_without_future_leakage() -> None:
    """The breakout must clear prior highs, not the signal's own high."""
    bars = [_bar(i) for i in range(48)]
    bars[15] = _bar(15, high=103)
    bars.append(_bar(48, high=102.5, close=102, volume=151))
    signal = observe(bars, 48)
    assert signal.setup == "breakout"
    assert signal.target == signal.resistance == 103
    assert (
        decide(CASH, signal, POLICY, _Fixed(100)).reason
        == "costs_exceed_target"
    )
    assert signal == observe([*bars, _bar(49, high=999)], 48)


def test_reclaim_engulfing_and_zero_volume() -> None:
    """A candle can be recognised but ineligible for trading."""
    bars = [_bar(i) for i in range(47)] + [_bar(47, close=99.5)]
    bars.append(_bar(48, open=99, low=98, close=100.5))
    signal = observe(bars, 48)
    assert signal.setup == "reclaim"
    assert signal.support == 99
    assert signal.features[-5:-2] == (True, False, False)
    bars[-1] = _bar(48, open=99, low=98, volume=0)
    assert observe(bars, 48).setup is None


@pytest.mark.parametrize("offset", [46, 47, 49])
def test_discontinuous_candles_rejected(offset: int) -> None:
    """No silent time compression, sorting or fabricated data."""
    with pytest.raises(ValueError, match="missing"):
        validate_series([_bar(i) for i in range(48)] + [_bar(offset)], POLICY)


@pytest.mark.parametrize("bad", [{"close": nan}, {"high": 98}, {"volume": -1}])
def test_malformed_market_input(bad: dict) -> None:
    """Reject non-finite prices and impossible candles."""
    with pytest.raises(ValueError):
        _bar(0, **bad)


@pytest.mark.parametrize(
    ("score", "expected"),
    [(nan, "invalid_forecast"), (10, "insufficient_edge"), (11, "enter")],
)
def test_model_threshold(score: float, expected: str) -> None:
    """Even a strong candle cannot bypass the net-edge floor."""
    assert decide(CASH, _candidate(), POLICY, _Fixed(score)).reason == expected


def test_missing_scorer_and_session_cutoff() -> None:
    """Never silently fall back to rules when the ML fit fails."""
    signal = _candidate()
    assert decide(CASH, signal, POLICY, None).reason == "insufficient_training"
    assert decide(CASH, signal, POLICY, None, baseline=True).reason == "enter"
    late = signal.bar.model_copy(update={"session_end": 50 * POLICY.seconds})
    choice = decide(CASH, replace(signal, bar=late), POLICY, _Fixed(100))
    assert choice.reason == "session_cutoff"


def test_hand_calculated_costs() -> None:
    """Commission and tax are applied to fills, not the initial budget."""
    policy = Policy(commission_bps=20, slippage_bps=0, purchase_tax_bps=50)
    assert unit_cost(100, policy) == pytest.approx(100.05 * 1.007)
    assert proceeds(100, policy) == pytest.approx(99.95 * 0.998)
    assert unit_cost(100, policy, quoted=True) == pytest.approx(100.70)
    assert proceeds(100, policy, quoted=True) == pytest.approx(99.80)


def test_account_conserves_cash_and_caps_risk() -> None:
    """Prevent early fills, double entries, leverage and stale reward."""
    signal = _candidate()
    now = signal.bar.start + POLICY.seconds
    assert buy(CASH, signal, 102, now - 1, POLICY) == CASH
    assert buy(CASH, signal, signal.target - 0.01, now, POLICY) == CASH
    active = buy(CASH, signal, 102, now, POLICY)
    assert active.position
    assert active.cash >= 15_000
    assert buy(active, signal, 102, now, POLICY) == active
    final, trade = sell(active, signal.stop, now + 1, "stop", POLICY)
    assert trade.net_gbp == pytest.approx(-100)
    assert final.cash == pytest.approx(CASH.cash + trade.net_gbp)
    assert final.position is None
    halted = mark(final, 19_300, POLICY)
    assert mark(halted, 20_001, POLICY).halted
    assert buy(halted, signal, 102, now, POLICY) == halted


@pytest.mark.parametrize(
    ("bar", "expected"),
    [
        (_bar(1, low=90, high=112), ("ambiguous_stop", 95)),
        (_bar(1, low=85, open=88), ("gap_stop", 88)),
        (_bar(1, high=111), ("target", 110)),
        (_bar(1, volume=0), None),
        (_bar(1), ("timeout", 100)),
    ],
)
def test_exit_priority(bar: Bar, expected: tuple | None) -> None:
    """Unknown intrabar ordering must not favour a profitable exit."""
    assert bar_exit(95, 110, bar, True) == expected


def test_labels_require_complete_horizon_and_handle_entry_bar() -> None:
    """A first-bar stop is a real loss, not an open trade until bar two."""
    signal = _candidate()
    future = [_bar(49, open=102, high=110, low=96)]
    assert outcome(signal, future, POLICY) is None
    future.extend(_bar(i) for i in range(50, 57))
    expected = proceeds(signal.stop, POLICY) / unit_cost(102, POLICY)
    assert outcome(signal, future, POLICY) == pytest.approx(
        (expected - 1) * 10000
    )
