"""Window-local price action. The bar being tested never sets its own level."""

from statistics import fmean

from app.agent.domain import Bar, Policy, Signal

LOOKBACK = 48


def validate_series(bars: list[Bar], policy: Policy) -> None:
    """Reject gaps, duplicates and reversals, except session breaks."""
    if len(bars) <= LOOKBACK:
        raise ValueError("Insufficient closed history")
    for previous, bar in zip(bars, bars[1:], strict=False):
        new_session = previous.session_end != bar.session_end
        if (
            new_session
            and previous.session_end == previous.start + policy.seconds
            and bar.start >= previous.session_end
        ):
            continue
        if new_session or bar.start - previous.start != policy.seconds:
            raise ValueError("Out-of-order or missing candle")


def _patterns(previous: Bar, bar: Bar) -> tuple[bool, bool, bool]:
    """Encode real-body engulfing, nested harami and lower-wick rejection."""
    red_green = previous.close < previous.open and bar.close > bar.open
    engulf = (
        red_green
        and bar.open <= previous.close
        and bar.close >= previous.open
        and bar.close - bar.open > previous.open - previous.close
    )
    harami = red_green and previous.close < bar.open < bar.close < previous.open
    body = abs(bar.close - bar.open)
    hammer = (
        body > 0
        and min(bar.open, bar.close) - bar.low >= 2 * body
        and bar.high - max(bar.open, bar.close) <= body / 2
    )
    return engulf, harami, hammer


def _setup(
    bar: Bar, floor: float, ceiling: float, relative_volume: float
) -> str | None:
    if bar.volume <= 0:
        return None
    if bar.low < floor < bar.close:
        return "reclaim"
    if bar.close > ceiling and relative_volume >= 1.5:
        return "breakout"
    return None


def _atr(history: list[Bar]) -> float:
    """Mean true range of the preceding 14 intervals, including gaps."""
    return fmean(
        max(bar.high, prev.close) - min(bar.low, prev.close)
        for prev, bar in zip(history[-15:-1], history[-14:], strict=True)
    )


def observe(bars: list[Bar], index: int) -> Signal:
    """Describe the market at one close using only a bounded prefix."""
    if index < LOOKBACK:
        raise ValueError("Incomplete feature window")
    history = bars[index - LOOKBACK : index]
    bar = bars[index]
    price = bar.close
    previous = history[-1]
    floor = min(b.low for b in history[-12:])
    ceiling = max(b.high for b in history[-12:])
    overhead = min(
        (
            b.high
            for i, b in enumerate(history[1:-1], start=1)
            if b.high > price
            and b.high >= max(history[i - 1].high, history[i + 1].high)
        ),
        default=None,
    )
    volume = sum(b.volume for b in history[-20:])
    turnover = sum(b.volume * b.close for b in history[-20:])
    vwap = turnover / volume if volume else price
    relative = 20 * bar.volume / volume if volume else 0
    atr = max(_atr(history), price * 0.0001)
    setup = _setup(bar, floor, ceiling, relative)
    stop = price - 1.5 * atr
    target = min(price + 3 * atr, overhead or float("inf"))
    features = (
        *(price / history[-n].close - 1 for n in (1, 4, 12, 48)),
        atr / price,
        relative,
        price / vwap - 1,
        (price - floor) / atr,
        (price - ceiling) / atr,
        (target - price) / atr,
        float(overhead is not None),
        *_patterns(previous, bar),
        float(setup == "reclaim"),
        float(setup == "breakout"),
    )
    return Signal(bar, features, setup, floor, overhead, stop, target)
