"""Further-research signals stay causal and selection ignores later years."""

from app.agent.domain import Bar
from app.agent.execution import Lots
from app.agent.research_next import choose, desire, replay_coin


def _bar(day: int, close: float) -> Bar:
    return Bar(
        start=day * 86_400,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=10,
    )


def test_momentum_signal_ignores_the_next_close() -> None:
    """A later rally cannot rewrite the decision already made."""
    bars = [_bar(day, 100) for day in range(40)]
    bars[39] = _bar(39, 110)
    before = desire("mom_28", bars, 39, False)
    bars.append(_bar(40, 150))
    assert before is True
    assert desire("mom_28", bars, 39, False) is True


def test_chooser_uses_only_the_rows_it_receives() -> None:
    """A weaker confirmation year cannot enter the 2023 ranking."""
    rows = [
        {"rule": "mom_28", "trades": 10, "net_usdt": 5},
        {"rule": "ema_16_64", "trades": 8, "net_usdt": 9},
    ]
    assert choose(rows)["rule"] == "ema_16_64"


def test_each_round_trip_can_count_as_a_win() -> None:
    """A later sale is judged on its own debit, not the previous trade."""
    bars = [_bar(day, 100 + day) for day in range(40)]
    report = replay_coin(bars, "mom_28", Lots(5, 5), 29 * 86_400, 40 * 86_400)
    assert report["trades"] >= 1
    assert report["wins"] == report["trades"]
    assert report["net_usdt"] > 0
