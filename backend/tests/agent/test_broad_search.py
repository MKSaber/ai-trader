"""Broad search helpers stay causal and keep idle cash when no coin leads."""

from app.agent.broad_search import _leader, candidates, cross_section
from app.agent.domain import Bar


def _flat(days: int) -> list[Bar]:
    return [
        Bar(
            start=day * 86_400,
            open=100,
            high=100,
            low=100,
            close=100,
            volume=10,
        )
        for day in range(days)
    ]


def test_broad_grid_keeps_the_deployed_rule() -> None:
    """The wider search still contains the frozen 28-day rule."""
    names = {rule.name for rule in candidates()}
    assert "mom_28" in names
    assert "vote" in names
    assert "mom_28_sma_50" in names


def test_leader_requires_a_positive_month() -> None:
    """A market with no rising coin produces no cross-sectional entry."""
    raw = {symbol: _flat(40) for symbol in ("BTC", "ETH", "SOL")}
    assert _leader(raw, 39 * 86_400) is None
    report = cross_section(raw, 30 * 86_400, 40 * 86_400)
    assert report["trades"] == 0
    assert report["net_usdt"] == 0
