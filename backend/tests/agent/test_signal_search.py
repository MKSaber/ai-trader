"""Signal gates stay causal and the chooser ignores later windows."""

from app.agent.domain import Bar
from app.agent.signal_search import FOMC, Market, Series, allowed, choose, names


def test_series_ignores_a_later_print() -> None:
    """A close stamped after the decision cannot change the reading."""
    series = Series((10, 20, 30), (1.0, 2.0, 9.0))
    assert series.at(20) == 2.0
    assert series.before(30, 1) == 2.0


def test_pair_requires_both_gates() -> None:
    """A pair stays shut when either named gate is shut."""
    start = min(FOMC) - 39 * 86_400
    bars = [
        Bar(
            start=start + day * 86_400,
            open=100,
            high=100 + day,
            low=100,
            close=100 + day,
            volume=10,
        )
        for day in range(40)
    ]
    market = _market(bars)
    assert allowed("hk", bars, 39, "BTC", market) is True
    assert allowed("fed", bars, 39, "BTC", market) is False
    assert allowed("hk+fed", bars, 39, "BTC", market) is False


def test_chooser_reads_only_the_rows_it_receives() -> None:
    """The 2023 ranking cannot see a later window."""
    rows = [
        {"rule": "mom_28", "trades": 10, "net_usdt": 5},
        {"rule": "hk", "trades": 8, "net_usdt": 9},
    ]
    assert choose(rows)["rule"] == "hk"
    assert "hk+fed" in names()
    assert names()[-1].count("+") == 8


def _market(bars: list[Bar]) -> Market:
    stamps = (bars[0].start, *(bar.start + 86_400 for bar in bars))
    flat = Series(stamps, tuple(100.0 for _ in stamps))
    funding = []
    basis = {}
    interest = {}
    for bar in bars:
        funding.extend(
            (
                (bar.start, 0.0001),
                (bar.start + 28_800, 0.0001),
                (bar.start + 57_600, 0.0001),
            )
        )
        basis[bar.start] = 0.0
        interest[bar.start] = 100.0
    return Market(
        flat,
        flat,
        flat,
        flat,
        {"BTC": funding},
        {"BTC": basis},
        {"BTC": interest},
    )
