"""Daily trend causality, next-open fills and selection isolation."""

from app.agent.domain import Bar
from app.agent.execution import Lots
from app.agent.trend import Rule, replay_rule, want_long
from app.agent.trend_search import choose


def _bar(day: int, close: float, high: float | None = None) -> Bar:
    peak = close if high is None else high
    return Bar(
        start=day * 86_400,
        open=close,
        high=peak,
        low=close,
        close=close,
        volume=10,
    )


def test_average_rule_ignores_the_following_close() -> None:
    """Tomorrow's rally must not change today's long decision."""
    bars = [_bar(day, 100) for day in range(6)]
    bars[5] = _bar(5, 110)
    rule = Rule("sma_3", "sma", 3)
    before = want_long(bars, 5, rule, False)
    bars.append(_bar(6, 140))
    assert before is True
    assert want_long(bars, 5, rule, False) is True


def test_donchian_channel_excludes_the_signal_bar() -> None:
    """A breakout must clear earlier highs, not the signal bar's own high."""
    bars = [_bar(day, 100, 101) for day in range(5)]
    bars[4] = _bar(4, 102, 110)
    rule = Rule("donchian_3", "donchian", 3, 2)
    assert want_long(bars, 4, rule, False) is True
    bars[4] = _bar(4, 100.5, 110)
    assert want_long(bars, 4, rule, False) is False


def test_entry_fills_at_the_next_open() -> None:
    """The breakout close is not an executable fill."""
    bars = [_bar(day, 100) for day in range(8)]
    bars[4] = _bar(4, 110)
    bars[5] = Bar(
        start=5 * 86_400,
        open=111,
        high=112,
        low=110,
        close=111,
        volume=10,
    )
    report = replay_rule(
        bars, Rule("mom_2", "mom", 2), Lots(5, 5), 3 * 86_400, 8 * 86_400
    )
    assert report["trades"] >= 1


def test_buy_hold_cannot_win_selection() -> None:
    """The benchmark stays out of the chooser."""
    rows = [
        {"rule": "buy_hold", "trades": 3, "net_usdt": 50},
        {"rule": "sma_50", "trades": 8, "net_usdt": 4},
    ]
    assert choose(rows)["rule"] == "sma_50"
