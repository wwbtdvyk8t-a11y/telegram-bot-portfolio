"""Transactional booking core; Telegram is not needed to exercise it."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


class BookingError(Exception):
    """Publicly displayable booking error."""


def utc_timestamp(value: datetime) -> int:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("An aware datetime is required")
    return int(value.timestamp())


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.transaction() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS slots (
                    id INTEGER PRIMARY KEY,
                    starts_at INTEGER NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS bookings (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    slot_id INTEGER NOT NULL REFERENCES slots(id),
                    active INTEGER NOT NULL DEFAULT 1,
                    reminded INTEGER NOT NULL DEFAULT 0
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_slot
                    ON bookings(slot_id) WHERE active = 1;
            """)

    @contextmanager
    def transaction(self):
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            with con:
                yield con
        finally:
            con.close()

    def add_slot(self, starts_at: datetime) -> int:
        value = utc_timestamp(starts_at)
        with self.transaction() as con:
            con.execute("INSERT OR IGNORE INTO slots(starts_at) VALUES (?)", (value,))
            return int(con.execute("SELECT id FROM slots WHERE starts_at=?", (value,)).fetchone()[0])

    def available(self, now: datetime, limit: int = 12):
        with self.transaction() as con:
            return con.execute("""
                SELECT id, starts_at FROM slots
                WHERE starts_at > ? AND NOT EXISTS (
                    SELECT 1 FROM bookings WHERE slot_id = slots.id AND active = 1
                ) ORDER BY starts_at LIMIT ?
            """, (utc_timestamp(now), limit)).fetchall()

    @staticmethod
    def _ensure_free(con, slot_id, now):
        match = con.execute("""
            SELECT id FROM slots WHERE id = ? AND starts_at > ? AND NOT EXISTS (
                SELECT 1 FROM bookings WHERE slot_id = slots.id AND active = 1
            )
        """, (slot_id, utc_timestamp(now))).fetchone()
        if not match:
            raise BookingError("Это время уже занято или недоступно. Выберите другое.")

    def book(self, user_id: int, slot_id: int, now: datetime) -> int:
        with self.transaction() as con:
            con.execute("BEGIN IMMEDIATE")
            self._ensure_free(con, slot_id, now)
            cur = con.execute("INSERT INTO bookings(user_id, slot_id) VALUES (?, ?)", (user_id, slot_id))
            return int(cur.lastrowid)

    def upcoming(self, user_id: int, now: datetime):
        with self.transaction() as con:
            return con.execute("""
                SELECT b.id, s.starts_at FROM bookings AS b JOIN slots AS s ON s.id=b.slot_id
                WHERE user_id = ? AND active = 1 AND s.starts_at > ?
                ORDER BY s.starts_at LIMIT 12
            """, (user_id, utc_timestamp(now))).fetchall()

    def cancel(self, user_id: int, booking_id: int, now: datetime):
        with self.transaction() as con:
            cur = con.execute("""
                UPDATE bookings SET active = 0 WHERE id = ? AND user_id = ? AND active = 1
                AND slot_id IN (SELECT id FROM slots WHERE starts_at > ?)
            """, (booking_id, user_id, utc_timestamp(now)))
            if cur.rowcount != 1:
                raise BookingError("Активная запись не найдена.")

    def reschedule(self, user_id: int, booking_id: int, slot_id: int, now: datetime):
        with self.transaction() as con:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute("""
                SELECT b.slot_id FROM bookings b JOIN slots s ON s.id=b.slot_id
                WHERE b.id=? AND b.user_id=? AND b.active=1 AND s.starts_at>?
            """, (booking_id, user_id, utc_timestamp(now))).fetchone()
            if cur is None:
                raise BookingError("Активная запись не найдена.")
            if cur[0] == slot_id:
                return
            self._ensure_free(con, slot_id, now)
            con.execute("UPDATE bookings SET slot_id=?, reminded=0 WHERE id=?", (slot_id, booking_id))

    def due(self, now: datetime):
        """One process polls pending reminders; acknowledge successful sends only."""
        start = utc_timestamp(now)
        end = utc_timestamp(now + timedelta(hours=24))
        with self.transaction() as con:
            return con.execute("""
                SELECT b.id, b.user_id, b.slot_id, s.starts_at
                FROM bookings b JOIN slots s ON s.id=b.slot_id
                WHERE b.active=1 AND b.reminded=0 AND s.starts_at > ? AND s.starts_at <= ?
                ORDER BY s.starts_at LIMIT 50
            """, (start, end)).fetchall()

    def mark_reminded(self, booking_id: int, slot_id: int):
        with self.transaction() as con:
            con.execute("""
                UPDATE bookings SET reminded=1 WHERE id=? AND slot_id=? AND active=1
            """, (booking_id, slot_id))


def format_msk(timestamp: int) -> str:
    msk = timezone(timedelta(hours=3))
    return datetime.fromtimestamp(timestamp, msk).strftime("%d.%m %H:%M МСК")


def seed(store: Store, now: datetime):
    msk = timezone(timedelta(hours=3))
    local = now.astimezone(msk)
    for day in range(1, 5):
        date = local + timedelta(days=day)
        for hour in (10, 12, 16):
            store.add_slot(date.replace(hour=hour, minute=0, second=0, microsecond=0))
