"""Orchestrate the GBP spot monitor using public data and local paper state."""

import json
import time

import httpx

from app.agent import feeds
from app.agent.domain import Book, Policy
from app.agent.forward import ENTRY_WINDOW, Event, consider, manage
from app.agent.journal import Journal
from app.agent.model import train
from app.agent.signals import observe
from app.agent.strategy import Decision, decide


def _scan(
    client: httpx.Client, symbol: str, book: Book, policy: Policy
) -> Event:
    bars = feeds.candles(client, symbol, policy)
    signal = observe(bars, len(bars) - 1)
    age = int(time.time()) - signal.bar.start - policy.seconds
    if not 0 <= age < policy.seconds:
        raise ValueError("Stale or future candle")
    if age > ENTRY_WINDOW:
        choice = Decision("missed_window")
    else:
        model = train(bars, policy) if signal.setup else None
        choice = decide(book, signal, policy, model)
    tick = feeds.quote(client, symbol) if choice.reason == "enter" else None
    return consider(book, signal, choice, tick, int(time.time()), policy)


def poll(
    client: httpx.Client, journal: Journal, symbol: str, policy: Policy
) -> Event | None:
    """Manage positions on every poll. Only rescan flat books on a new bar."""
    sequence, previous, latest = journal.latest(symbol, policy)
    book = latest.book
    now = int(time.time())
    if previous > now:
        raise ValueError("Clock moved backwards")
    if book.position:
        tick = feeds.quote(client, symbol)
        event = manage(book, tick, int(time.time()), policy)
    elif book.halted or now - now % policy.seconds <= book.last_signal:
        return None
    else:
        event = _scan(client, symbol, book, policy)
    journal.append(symbol, sequence, int(time.time()), policy, event)
    return event


def watch(
    client: httpx.Client, journal: Journal, symbols: list[str], policy: Policy
) -> None:
    """Isolate feed failures per instrument; storage errors stop the worker."""
    while True:
        for symbol in symbols:
            message = {
                "timestamp": int(time.time()),
                "paper": True,
                "symbol": symbol,
            }
            try:
                event = poll(client, journal, symbol, policy)
                message["action"] = event.action if event else "idle"
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
            ) as exc:
                message["error"] = str(exc)
            print(json.dumps(message), flush=True)
        time.sleep(30)
