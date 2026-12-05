"""Small, durable entitlement store. It never accepts money or calls Telegram."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS access_passes (
    user_id INTEGER PRIMARY KEY,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_paid_events (
    event_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    occurred_at INTEGER NOT NULL,
    duration_seconds INTEGER NOT NULL
);
"""


@dataclass(frozen=True)
class Grant:
    applied: bool
    expires_at: int


class AccessStore:
    def __init__(self, path: str | Path):
        self.path = path
        with self._connection() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def apply_demo_payment(
        self, event_id: str, user_id: int, occurred_at: int, duration_seconds: int
    ) -> Grant:
        """Apply one synthetic event, atomically with the access update."""
        if (
            not isinstance(event_id, str)
            or not event_id.strip()
            or len(event_id) > 128
            or type(user_id) is not int
            or not 1 <= user_id <= 2**52
            or type(occurred_at) is not int
            or not 0 <= occurred_at <= 253402300799
            or type(duration_seconds) is not int
            or not 1 <= duration_seconds <= 366 * 86400
        ):
            raise ValueError("Invalid synthetic event")
        payload = (user_id, occurred_at, duration_seconds)
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            recorded = db.execute(
                "SELECT user_id, occurred_at, duration_seconds FROM demo_paid_events "
                "WHERE event_id = ?",
                (event_id,),
            ).fetchone()
            current = db.execute(
                "SELECT expires_at FROM access_passes WHERE user_id = ?", (user_id,)
            ).fetchone()
            if recorded is not None:
                if recorded != payload:
                    raise ValueError("The same event ID has a different payload")
                return Grant(False, current[0])
            expires_at = max(occurred_at, current[0] if current else 0) + duration_seconds
            if expires_at > 253402300799:
                raise ValueError("Expiration timestamp out of range")
            db.execute("INSERT INTO demo_paid_events VALUES (?, ?, ?, ?)", (event_id, *payload))
            db.execute(
                "INSERT INTO access_passes VALUES (?, ?) ON CONFLICT(user_id) "
                "DO UPDATE SET expires_at = excluded.expires_at",
                (user_id, expires_at),
            )
            return Grant(True, expires_at)

    def expiration(self, user_id: int) -> int | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT expires_at FROM access_passes WHERE user_id = ?", (user_id,)
            ).fetchone()
        return row[0] if row else None

    def active(self, user_id: int, now: int) -> bool:
        expires_at = self.expiration(user_id)
        return expires_at is not None and now < expires_at
