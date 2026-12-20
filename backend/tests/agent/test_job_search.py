"""Book jobs stay aligned and a mix splits the same book."""

from app.agent.job_search import BOOK, choose, names


def test_names_include_jobs_and_mixes() -> None:
    """The grid is every job alone, then every pair."""
    found = names()
    assert found[:6] == [
        "mom_28",
        "hedge",
        "leader",
        "cut",
        "weekly",
        "pair",
    ]
    assert "mom_28+hedge" in found
    assert len(found) == 21


def test_chooser_reads_only_the_rows_it_receives() -> None:
    """A weaker later window cannot enter the 2023 ranking."""
    rows = [
        {"rule": "mom_28", "trades": 10, "net_usdt": 5},
        {"rule": "hedge", "trades": 3, "net_usdt": 9},
    ]
    assert choose(rows)["rule"] == "hedge"
    assert BOOK > 0
