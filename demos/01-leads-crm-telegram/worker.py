"""An outbox worker that retries temporary Telegram delivery failures."""
from __future__ import annotations

import argparse
import logging
import os
import time
from contextlib import closing
from typing import Callable

import httpx

from app import MAX_ATTEMPTS, Lead, db, init

log = logging.getLogger("lead-router")


def claim(path: str, now: int):
    with closing(db(path)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "UPDATE outbox SET status='failed' WHERE status='sending' AND lease_until<=? AND attempts>=?",
            (now, MAX_ATTEMPTS),
        )
        row = con.execute("""
            SELECT o.event_id,o.attempts,l.payload FROM outbox o JOIN crm_leads l USING(event_id)
            WHERE (status='pending' AND ready_at<=?) OR (status='sending' AND lease_until<=?)
            ORDER BY ready_at,o.event_id LIMIT 1
        """, (now, now)).fetchone()
        if row:
            con.execute(
                "UPDATE outbox SET attempts=attempts+1,status='sending',lease_until=? WHERE event_id=?",
                (now + 60, row["event_id"]),
            )
        return row


def deliver_once(path: str, send: Callable[[Lead], None], now: int | None = None) -> str | None:
    now = int(time.time()) if now is None else now
    row = claim(path, now)
    if row is None:
        return None
    attempts = row["attempts"] + 1
    try:
        send(Lead.model_validate_json(row["payload"]))
    except Exception as exc:
        # Do not log request URLs, Bot API tokens, lead contents or tracebacks.
        log.warning("Delivery failed: %s (attempt %s)", type(exc).__name__, attempts)
        state = "failed" if attempts >= MAX_ATTEMPTS else "pending"
    else:
        state = "sent"
    with closing(db(path)) as con, con:
        con.execute("""
            UPDATE outbox SET status=?,ready_at=?,lease_until=0
            WHERE event_id=? AND status='sending' AND attempts=?
        """, (state, now + 5 * 2 ** (attempts - 1), row["event_id"], attempts))
    return state


def mock_send(lead: Lead) -> None:
    log.info("Mock Telegram notification delivered")


def telegram_send(token: str, chat_id: str) -> Callable[[Lead], None]:
    def send(lead: Lead) -> None:
        message = f"Новая заявка {lead.event_id}\nИмя: {lead.name}\nКонтакт: {lead.contact}\nТема: {lead.subject}"
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=10,
        )
        response.raise_for_status()
        if not response.json().get("ok"):
            raise RuntimeError("Telegram rejected the message")
    return send


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="process at most one lead; then exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    path = os.getenv("LEAD_DB", "data/demo.sqlite3")
    init(path)
    mode = os.getenv("TELEGRAM_MODE", "mock")
    if mode == "live":
        send = telegram_send(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"])
    elif mode == "mock":
        send = mock_send
    else:
        parser.error("TELEGRAM_MODE must be mock or live")
    while True:
        result = deliver_once(path, send)
        if args.once:
            return
        if result is None:
            time.sleep(2)


if __name__ == "__main__":
    main()
