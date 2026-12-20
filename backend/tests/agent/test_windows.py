"""Candle-window causality, gap filling and selection isolation."""

from app.agent.candles import Window, fill, observe_window, rollup
from app.agent.domain import Bar
from app.agent.execution import Lots
from app.agent.signals import observe
from app.agent.window_search import BASELINE, choose, replay_window


def _bar(start: int, **changes: float) -> Bar:
    values = dict(open=100, high=101, low=99, close=100, volume=100)
    return Bar(start=start, **(values | changes))


def test_default_window_matches_v3_setup() -> None:
    """The research clock must reproduce the frozen v3 rule levels."""
    bars = [_bar(i * 900) for i in range(48)]
    bars.append(_bar(48 * 900, high=103, close=102, volume=180))
    classic = observe(bars, 48)
    windowed = observe_window(bars, 48, BASELINE)
    assert windowed.setup == classic.setup == "breakout"
    assert windowed.stop == classic.stop
    assert windowed.target == classic.target
    assert windowed.support == classic.support
    assert windowed.resistance == classic.resistance


def test_future_candle_cannot_change_the_window() -> None:
    """A later high must not rewrite the signal already closed."""
    bars = [_bar(i * 900) for i in range(50)]
    bars[49] = _bar(49 * 900, high=103, close=102, volume=180)
    before = observe_window(bars, 48, BASELINE)
    bars.append(_bar(50 * 900, high=140, close=130, volume=400))
    after = observe_window(bars, 48, BASELINE)
    assert before == after


def test_gap_fill_is_flat_and_untradeable() -> None:
    """A missing exchange bar becomes a zero-volume placeholder."""
    rows = [_bar(0), _bar(1800, close=101, open=101, high=101, low=101)]
    bars, inserted = fill(rows, 0, 2700)
    assert inserted == 1
    assert bars[1].start == 900
    assert bars[1].volume == 0
    assert bars[1].close == 100
    rolled = rollup(
        [_bar(i * 900, volume=0 if i == 1 else 10) for i in range(4)], 60
    )
    assert len(rolled) == 1
    assert rolled[0].volume == 30


def test_selection_ignores_holdout_profit() -> None:
    """The chooser ranks only the rows it is given."""
    rows = [
        {
            "minutes": 15,
            "lookback": 48,
            "level": 12,
            "horizon": 8,
            "trades": 40,
            "net_usdt": 5,
        },
        {
            "minutes": 60,
            "lookback": 24,
            "level": 6,
            "horizon": 4,
            "trades": 40,
            "net_usdt": 1,
        },
    ]
    assert choose(rows)["minutes"] == 15
    assert choose([{**rows[0], "trades": 3}]) is None


def test_entry_waits_for_the_next_open() -> None:
    """A breakout close cannot fill inside its own candle."""
    window = Window(15, 24, 6, 4)
    bars = [_bar(i * 900) for i in range(40)]
    bars[30] = _bar(30 * 900, high=104, close=103, volume=200)
    for i in range(31, 36):
        bars[i] = _bar(i * 900, open=103, high=103.2, low=102.8, close=103)
    report = replay_window(bars, window, Lots(5, 5), 25 * 900, 40 * 900)
    assert report["trades"] >= 1
    assert report["opened"] == 31 * 900
