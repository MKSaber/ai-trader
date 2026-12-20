"""Causal candle windows built from closed 15-minute bars."""

from dataclasses import dataclass

from app.agent.domain import Bar, Signal
from app.agent.signals import _atr, _setup

BASE = 900
VOLUME = 20


@dataclass(frozen=True)
class Window:
    """One frozen candle clock: bar size, history, level and hold."""

    minutes: int
    lookback: int
    level: int
    horizon: int

    def __post_init__(self) -> None:
        """Reject windows that cannot form a prior level or ATR."""
        if self.minutes not in {15, 60, 240, 1440}:
            raise ValueError("Unsupported candle interval")
        if self.lookback < VOLUME or not 2 <= self.level <= self.lookback:
            raise ValueError("Invalid lookback or level window")
        if self.horizon < 1:
            raise ValueError("Horizon must be positive")


def fill(
    rows: list[Bar], start: int, end: int, step: int = BASE
) -> tuple[list[Bar], int]:
    """Insert untradeable flat bars for exchange gaps. Do not invent volume."""
    if start >= end or start % step or end % step:
        raise ValueError("Invalid candle range")
    found = {bar.start: bar for bar in rows}
    if len(found) != len(rows):
        raise ValueError("Duplicate candle")
    bars: list[Bar] = []
    inserted = 0
    previous: float | None = None
    for stamp in range(start, end, step):
        bar = found.get(stamp)
        if bar is None:
            if previous is None:
                raise ValueError(f"Missing opening candle at {stamp}")
            bar = Bar(
                start=stamp,
                open=previous,
                high=previous,
                low=previous,
                close=previous,
                volume=0,
            )
            inserted += 1
        elif bar.start % step:
            raise ValueError(f"Unaligned candle at {bar.start}")
        bars.append(bar)
        previous = bar.close
    return bars, inserted


def rollup(bars: list[Bar], minutes: int) -> list[Bar]:
    """Aggregate contiguous 15-minute bars into a coarser closed candle."""
    if minutes == 15:
        return bars
    span = minutes // 15
    if minutes % 15 or len(bars) % span:
        raise ValueError("Candle count does not fill the interval")
    rolled = []
    for offset in range(0, len(bars), span):
        group = bars[offset : offset + span]
        start = group[0].start
        if start % (minutes * 60):
            raise ValueError(f"Unaligned interval at {start}")
        rolled.append(
            Bar(
                start=start,
                open=group[0].open,
                high=max(bar.high for bar in group),
                low=min(bar.low for bar in group),
                close=group[-1].close,
                volume=sum(bar.volume for bar in group),
            )
        )
    return rolled


def _overhead(history: list[Bar], price: float) -> float | None:
    """Nearest confirmed swing high above the close, excluding the edges."""
    return min(
        (
            bar.high
            for i, bar in enumerate(history[1:-1], start=1)
            if bar.high > price
            and bar.high >= max(history[i - 1].high, history[i + 1].high)
        ),
        default=None,
    )


def observe_window(bars: list[Bar], index: int, window: Window) -> Signal:
    """Score one closed candle from history that ends before that candle."""
    if index < window.lookback:
        raise ValueError("Incomplete feature window")
    history = bars[index - window.lookback : index]
    bar = bars[index]
    price = bar.close
    floor = min(item.low for item in history[-window.level :])
    ceiling = max(item.high for item in history[-window.level :])
    volume = sum(item.volume for item in history[-VOLUME:])
    relative = VOLUME * bar.volume / volume if volume else 0
    atr = max(_atr(history), price * 0.0001)
    setup = _setup(bar, floor, ceiling, relative)
    overhead = _overhead(history, price)
    stop = price - 1.5 * atr
    target = min(price + 3 * atr, overhead or float("inf"))
    return Signal(bar, (), setup, floor, overhead, stop, target)
