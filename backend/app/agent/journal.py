"""Local append-only paper journal. No Pattern Lab database migrations."""

import sqlite3
from pathlib import Path

from app.agent.domain import Book, Policy
from app.agent.forward import Event


class Journal:
    """A unique sequence per market prevents concurrent duplicate decisions."""

    def __init__(self, path: Path) -> None:
        """Create or reopen a local run; never reset an existing account."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS events (
               symbol TEXT NOT NULL, sequence INTEGER NOT NULL,
               timestamp INTEGER NOT NULL, policy TEXT NOT NULL,
               event TEXT NOT NULL, PRIMARY KEY (symbol, sequence))"""
        )

    def close(self) -> None:
        """Release the database handle."""
        self._db.close()

    def latest(self, symbol: str, policy: Policy) -> tuple[int, int, Event]:
        """Fail on configuration drift instead of mixing experiments."""
        row = self._db.execute(
            """SELECT sequence, timestamp, policy, event FROM events
               WHERE symbol = ? ORDER BY sequence DESC LIMIT 1""",
            (symbol,),
        ).fetchone()
        if row is None:
            book = Book(cash=policy.cash, peak=policy.cash)
            return 0, 0, Event(book=book, action="initial")
        if Policy.model_validate_json(row[2]) != policy:
            raise ValueError("Policy changed: use a separate journal")
        return row[0], row[1], Event.model_validate_json(row[3])

    def append(
        self, symbol: str, previous: int, now: int, policy: Policy, event: Event
    ) -> None:
        """Commit state and its cause atomically or reject a stale writer."""
        with self._db:
            self._db.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                (
                    symbol,
                    previous + 1,
                    now,
                    policy.model_dump_json(),
                    event.model_dump_json(),
                ),
            )
