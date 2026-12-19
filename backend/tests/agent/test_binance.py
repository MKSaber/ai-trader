"""Offline market data, fractional lot, and conversion checks."""

from pathlib import Path

import httpx
import pytest

from app.agent.benchmark import account, portfolio
from app.agent.binance import download, load, timestamp
from app.agent.execution import Lots


def _response(request: httpx.Request) -> httpx.Response:
    assert request.url.params["symbol"] == "BTCUSDT"
    assert request.url.params["endTime"] == "899999"
    return httpx.Response(
        200,
        json=[
            [0, "100", "105", "99", "101", "1", 299999],
            [300000, "101", "102", "98", "100", "3", 599999],
            [600000, "100", "104", "99", "102", "2", 899999],
        ],
    )


def test_download_validation_and_rollup(tmp_path: Path) -> None:
    """Preserve the last five-minute return and all OHLCV extrema."""
    path = tmp_path / "snapshot.csv"
    with httpx.Client(transport=httpx.MockTransport(_response)) as client:
        download(client, "BTC", 0, 900, path)
        download(client, "BTC", 0, 900, path)
    market = load(path, 0, 900)
    (bar,) = market.bars
    assert (bar.open, bar.high, bar.low, bar.close) == (100, 105, 98, 102)
    assert bar.volume == 6
    assert market.fast == pytest.approx([0.02])
    with pytest.raises(ValueError):
        load(path, 0, 1800)


def test_invalid_page_never_published(tmp_path: Path) -> None:
    """Missing or duplicate bars must not poison the next run."""
    path = tmp_path / "snapshot.csv"
    rows = [[0, 1, 1, 1, 1, 1, 299999]] * 3
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=rows))
    with (
        httpx.Client(transport=transport) as client,
        pytest.raises(ValueError, match="Invalid BTC"),
    ):
        download(client, "BTC", 0, 900, path)
    assert not path.exists()


@pytest.mark.parametrize("value", ["2025-04-01", "2025-04-01T00:02Z"])
def test_ambiguous_dates_rejected(value: str) -> None:
    """Require timezone and alignment."""
    with pytest.raises(ValueError):
        timestamp(value)


def test_lots_never_round_up() -> None:
    """Reject dust even when nearest rounding could pass the minimum."""
    lots = Lots(5, 5)
    assert lots.round_down(0.000049999, 100000) == 0
    assert lots.round_down(0.000059999, 100000) == 0.00005


def test_quote_profit_is_not_currency_profit() -> None:
    """A losing trade can coexist with an increase in sterling."""
    report = account(
        {
            "net_gbp": -1,
            "trades": 1,
            "ledger": [
                {
                    "net_gbp": -1,
                    "price": 101,
                    "position": {"entry": 100, "quantity": 0.5},
                }
            ],
        }
    )
    assert report["cost_usdt"] == 1.5
    assert "net_gbp" not in report["ledger"][0]
    totals = portfolio({"BTC": {"model": report}}, "model", 5000, 0.8, 1)
    assert totals["final_gbp"] == 6249
    assert totals["vs_idle_gbp"] == -1
    assert totals["net_fixed_gbp"] == -0.8
