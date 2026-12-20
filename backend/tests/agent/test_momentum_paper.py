"""Paper momentum decisions use closed days and public prices only."""

from app.agent.domain import Bar
from app.agent.momentum_paper import closed_bars, decide, fresh_book
from app.agent.trend import DAY


def _row(day: int, close: float) -> list:
    start = day * DAY * 1000
    return [start, close, close, close, close, 10, start + DAY * 1000 - 1]


def test_forming_daily_candle_is_ignored() -> None:
    """The unfinished day cannot create a signal."""
    now = 40 * DAY + 100
    rows = [_row(day, 100 + day) for day in range(41)]
    bars = closed_bars(rows, now)
    assert bars[-1].start == 39 * DAY
    assert all(isinstance(bar, Bar) for bar in bars)


def test_paper_buy_waits_for_positive_momentum() -> None:
    """A flat book buys only after the closed 28-day return is positive."""
    bars = [
        Bar(
            start=day * DAY,
            open=100,
            high=100,
            low=100,
            close=100,
            volume=10,
        )
        for day in range(30)
    ]
    flat = decide(fresh_book(), bars, 100, "BTC")
    assert flat["action"] == "flat"
    assert flat["quantity"] == 0
    bars[-1] = bars[-1].model_copy(update={"close": 110, "high": 110})
    bought = decide(fresh_book(), bars, 111, "BTC")
    assert bought["action"] == "buy"
    assert bought["quantity"] > 0
    again = decide(bought, bars, 120, "BTC")
    assert again["action"] == "buy"
    assert again["quantity"] == bought["quantity"]
