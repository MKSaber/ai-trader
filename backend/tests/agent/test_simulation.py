"""Deterministic ML, portfolio and public-feed integration simulations."""

import json
import sqlite3
from contextlib import closing
from email.utils import formatdate
from pathlib import Path

import httpx
import pytest

from app.agent import feeds, monitor
from app.agent.domain import Bar, Book, Policy, Quote, Scorer
from app.agent.experiment import compare, fit_linear
from app.agent.forward import consider, manage
from app.agent.journal import Journal
from app.agent.model import train
from app.agent.replay import replay
from app.agent.signals import observe
from app.agent.strategy import Decision

POLICY = Policy()


def _trend(count: int) -> list[Bar]:
    # Deliberately exaggerated continuation, not a market-return estimate.
    bars = []
    for i in range(count):
        price = 10 * 1.012**i
        bars.append(
            Bar(
                start=i * POLICY.seconds,
                open=price,
                high=price * 1.014,
                low=price * 0.998,
                close=price * 1.012,
                volume=300 if i % 10 == 0 else 100,
            )
        )
    return bars


def test_walk_forward_is_repeatable_and_profitable_on_planted_trend() -> None:
    """Exercise a real tree fit, refits, next opens, fees and target exits."""
    bars = _trend(420)
    lengths = []

    def tracked(prefix: list[Bar], policy: Policy) -> Scorer | None:
        lengths.append(len(prefix))
        assert bars[: len(prefix)] == prefix
        return train(prefix, policy)

    result = replay(bars, POLICY, warmup=200, trainer=tracked)
    assert lengths == [201, 297, 393]
    assert replay(bars, POLICY, warmup=200) == result
    for name in ("model", "rules"):
        report = result[name]
        assert report["trades"] > 10
        assert report["net_gbp"] > 0
        ledger = report["ledger"]
        assert ledger[0]["position"]["opened"] == bars[201].start
        assert ledger[0]["position"]["entry"] == bars[201].open
        assert sum(t["net_gbp"] for t in ledger) == pytest.approx(
            report["net_gbp"], abs=0.005
        )
    assert result["model"]["brier"] == 0
    assert result["cash_net_gbp"] == 0
    assert json.dumps(result, allow_nan=False)


def test_flat_market_and_insufficient_labels_abstain() -> None:
    """No trades is not 100% accuracy."""
    bars = _trend(82)
    assert train(bars, POLICY) is None
    report = replay(bars, POLICY, warmup=50)
    assert report["model"]["decisions"]["insufficient_training"] > 0
    assert report["model"]["win_rate"] is None
    flat = [
        Bar(start=b.start, open=1, high=1, low=1, close=1, volume=1)
        for b in bars
    ]
    assert replay(flat, POLICY, warmup=50)["rules"]["trades"] == 0


def test_comparison_refits_costs_without_changing_the_running_policy() -> None:
    """Two-class training on a planted mix of continuations and reversals."""
    bars = _trend(300)
    assert fit_linear(bars, POLICY) is None
    for i in range(7, len(bars), 17):
        bars[i] = bars[i].model_copy(update={"low": bars[i].open * 0.95})
    assert fit_linear(bars, POLICY) is not None
    runs = compare(bars, POLICY, warmup=200, fees=[10, 500])
    assert runs[0]["linear"]["scored_outcomes"] > 0
    assert runs[0]["first_test_open"] == runs[1]["first_test_open"]
    assert runs[0]["rules"]["trades"] > runs[1]["rules"]["trades"]
    assert runs[1]["trees"]["trades"] == 0
    assert POLICY.commission_bps == 80
    with pytest.raises(ValueError):
        compare(bars, POLICY, warmup=200, fees=[-1])


def test_replay_drawdown_halt_survives_gap() -> None:
    """Do not cap loss at the stop if the next opening print gaps through it."""
    bars = _trend(120)
    bars[52] = Bar(
        start=bars[52].start, open=1, high=1, low=1, close=1, volume=1
    )
    result = replay(bars, POLICY, warmup=50)["rules"]
    assert result["trades"] == 1
    assert result["ledger"][0]["reason"] == "gap_stop"
    assert result["halted"]
    assert result["decisions"]["drawdown_halt"] > 0


def test_existing_equity_fixture_is_normalised() -> None:
    """Exercise the repository's synthetic GBX intraday schema."""
    path = Path(__file__).parents[2] / "sample_data/synthetic_intraday_5m.csv"
    policy = Policy(asset="equity", interval=5, purchase_tax_bps=50)
    bars = feeds.read_csv(path, "VOD.L", policy)
    assert bars[0].open == 0.75
    assert bars[-1].start + policy.seconds == bars[-1].session_end
    assert replay(bars, policy, warmup=50)["model"]["trades"] == 0


def _quote(now: int, bid: float, size: float = 10) -> Quote:
    return Quote(
        timestamp=now, bid=bid, ask=bid * 1.001, bid_size=size, ask_size=10
    )


def test_forward_rejections_and_latched_thin_stop() -> None:
    """A stale snapshot cannot fill; a thin book cannot erase a pending exit."""
    bars = _trend(51)
    signal = observe(bars, 50)
    now = 51 * POLICY.seconds
    account = Book(cash=POLICY.cash, peak=POLICY.cash)
    entry = Decision("enter")
    tick = _quote(now, signal.bar.close)
    with pytest.raises(ValueError, match="Stale"):
        consider(account, signal, entry, tick, now + 11, POLICY)
    wide = tick.model_copy(update={"ask": tick.bid * 1.1})
    assert (
        consider(account, signal, entry, wide, now, POLICY).action
        == "wide_spread"
    )
    weak = _quote(now, tick.bid, 0.1)
    assert (
        consider(account, signal, entry, weak, now, POLICY).action == "weak_bid"
    )
    event = consider(account, signal, entry, tick, now, POLICY)
    assert event.action == "paper_buy"
    assert event.book.position.quantity == tick.ask_size
    low = _quote(now + 1, signal.stop * 0.98, size=1)
    waiting = manage(event.book, low, now + 1, POLICY)
    assert waiting.action == "thin_bid"
    assert waiting.book.pending_exit == "stop"
    sale = manage(waiting.book, _quote(now + 2, tick.bid), now + 2, POLICY)
    assert sale.trade.reason == "stop"
    assert sale.book.pending_exit is None
    assert sale.book.position is None
    assert sale.book.cash == pytest.approx(account.cash + sale.trade.net_gbp)


def test_poll_enters_exits_and_survives_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulate Kraken, including a corrupt forming bar that must be ignored."""
    bars = _trend(201)
    now = len(bars) * POLICY.seconds
    price = bars[-1].close
    requests = []

    def server(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.params["pair"] == "XXBTZGBP"
        requests.append(request.url.path)
        if request.url.path == "/0/public/OHLC":
            data = [
                [b.start, b.open, b.high, b.low, b.close, 0, b.volume, 1]
                for b in bars
            ] + [["forming"]]
        else:
            assert request.url.path == "/0/public/Depth"
            data = {"asks": [[price * 1.001, 10]], "bids": [[price, 12]]}
        return httpx.Response(
            200,
            headers={"Date": formatdate(now, usegmt=True)},
            json={"error": [], "result": {"XXBTZGBP": data}},
        )

    monkeypatch.setattr(monitor.time, "time", lambda: now)
    path = tmp_path / "test.sqlite"
    with httpx.Client(transport=httpx.MockTransport(server)) as client:
        with closing(Journal(path)) as journal:
            event = monitor.poll(client, journal, "BTC", POLICY)
            assert event.action == "paper_buy"
            with pytest.raises(sqlite3.IntegrityError):
                journal.append("BTC", 0, now, POLICY, event)
        now += 30
        price *= 1.2
        with closing(Journal(path)) as journal:
            assert journal.latest("BTC", POLICY)[2] == event
            exit_event = monitor.poll(client, journal, "BTC", POLICY)
            assert exit_event.action == "paper_sell"
            assert exit_event.trade.reason == "target"
            assert monitor.poll(client, journal, "BTC", POLICY) is None
            assert journal.latest("BTC", POLICY)[0] == 2
            with pytest.raises(ValueError, match="Policy changed"):
                journal.latest("BTC", Policy(cash=10))
    assert len(requests) == 3


def test_feed_failure_writes_no_fallback(tmp_path: Path) -> None:
    """A public API error must not silently produce a synthetic decision."""
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"error": ["unavailable"]})
    )
    with (
        httpx.Client(transport=transport) as client,
        closing(Journal(tmp_path / "paper.sqlite")) as journal,
    ):
        with pytest.raises(ValueError, match="unavailable"):
            monitor.poll(client, journal, "BTC", POLICY)
        assert journal.latest("BTC", POLICY)[0] == 0


def test_forward_timeout_and_late_signal() -> None:
    """No catch-up buys after downtime, and no holding past a fresh timeout."""
    signal = observe(_trend(51), 50)
    now = 51 * POLICY.seconds
    book = Book(cash=POLICY.cash, peak=POLICY.cash)
    tick = _quote(now, signal.bar.close)
    late = _quote(now + 180, tick.bid)
    rejected = consider(
        book, signal, Decision("enter"), late, now + 180, POLICY
    )
    assert rejected.action == "late_quote"
    assert rejected.book.position is None
    bought = consider(book, signal, Decision("enter"), tick, now, POLICY)
    expiry = now + POLICY.horizon * POLICY.seconds
    sale = manage(bought.book, _quote(expiry, tick.bid), expiry, POLICY)
    assert sale.trade.reason == "timeout"
    assert sale.trade.net_gbp < 0


def test_future_perturbation_cannot_change_past_fills() -> None:
    """Perturb only the held-out tail, not the prior prefix or split points."""
    bars = _trend(380)
    baseline = replay(bars, POLICY, warmup=200)
    cutoff = bars[300].start
    shock = [
        Bar(start=b.start, open=1, high=1, low=1, close=1, volume=1)
        for b in bars[300:]
    ]
    changed = replay(bars[:300] + shock, POLICY, warmup=200)
    for name in ("model", "rules"):
        prior = [t for t in baseline[name]["ledger"] if t["exited"] <= cutoff]
        assert prior
        assert prior == [
            t for t in changed[name]["ledger"] if t["exited"] <= cutoff
        ]
