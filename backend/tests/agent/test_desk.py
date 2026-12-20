"""Paper desk sizing, halts and funding cash flows."""

from app.agent.desk import buy, fresh, mark, sell
from app.agent.funding import replay_coin, utc_seconds
from app.agent.funding_paper import fresh as fresh_hedge
from app.agent.funding_paper import mark as mark_hedge
from app.agent.funding_paper import open_hedge, settle


def test_desk_buy_and_sell_change_cash() -> None:
    """A paper round trip pays costs and leaves the coin flat."""
    state = fresh()
    buy(state, "BTC", 100_000, 1)
    assert state["books"]["BTC"]["quantity"] > 0
    sell(state, "BTC", 100_000, 2)
    assert state["books"]["BTC"]["quantity"] == 0
    assert state["books"]["BTC"]["cash"] < state["peak"] / 3


def test_halt_blocks_the_next_buy() -> None:
    """A 10% fall stops new paper buys and still allows a sale."""
    state = fresh()
    buy(state, "BTC", 100, 1)
    mark(state, {"BTC": 50, "ETH": 1, "SOL": 1})
    assert state["halted"] is True
    sell(state, "BTC", 50, 2)
    assert state["books"]["BTC"]["quantity"] == 0


def test_archive_stamps_become_utc_seconds() -> None:
    """Spot archives switched from milliseconds to microseconds in 2025."""
    assert utc_seconds(1_672_531_200_000) == 1_672_531_200
    assert utc_seconds(1_735_689_600_000_000) == 1_735_689_600


def test_short_receives_positive_funding() -> None:
    """Positive funding increases the hedged book before exit costs."""
    spot = {
        0: {"open": 100, "close": 100},
        86_400: {"open": 100, "close": 100},
    }
    funding = [(0, 0.01), (28_800, 0.01), (57_600, 0.01)]
    flat = replay_coin(spot, spot, [], 1_000, 0, 172_800, gated=False)
    paid = replay_coin(spot, spot, funding, 1_000, 0, 172_800, gated=False)
    assert paid["funding_usdt"] > 0
    assert paid["net_usdt"] > flat["net_usdt"]


def test_paper_hedge_skips_funding_before_entry() -> None:
    """The opening poll records the clock and does not collect old funding."""
    book = fresh_hedge()["books"]["BTC"]
    book = settle(book, [(100, 0.01, 100_000)])
    book = open_hedge(book, 100_000, 100_000, "BTC")
    opened = book["cash"]
    book = settle(book, [(100, 0.01, 100_000), (200, 0.01, 100_000)])
    assert book["funding_usdt"] > 0
    assert book["cash"] > opened
    again = settle(book, [(100, 0.01, 100_000), (200, 0.01, 100_000)])
    assert again["funding_usdt"] == book["funding_usdt"]
    before = mark_hedge(
        open_hedge(
            settle(fresh_hedge()["books"]["BTC"], [(100, 0.01, 100_000)]),
            100_000,
            100_000,
            "BTC",
        ),
        100_000,
        100_000,
    )
    marked = mark_hedge(again, 100_000, 100_000)
    assert marked["equity_usdt"] > before["equity_usdt"]
