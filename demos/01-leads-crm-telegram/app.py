"""Signed lead ingestion and a durable SQLite outbox."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

LIMIT = 16_384
WINDOW = 300
MAX_ATTEMPTS = 5
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class Lead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
    name: Text
    contact: Text
    subject: Text


def signature(secret: str, stamp: str, raw: bytes) -> str:
    return hmac.digest(secret.encode(), stamp.encode() + b"." + raw, "sha256").hex()


def db(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(db(path)) as con, con:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS crm_leads (
            event_id TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS outbox (
            event_id TEXT PRIMARY KEY REFERENCES crm_leads (event_id),
            status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
            ready_at INTEGER NOT NULL DEFAULT 0, lease_until INTEGER NOT NULL DEFAULT 0
        );
        """)


def ingest(path: str, lead: Lead) -> bool:
    data = json.dumps(lead.model_dump(), ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(data.encode()).hexdigest()
    with closing(db(path)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT digest FROM crm_leads WHERE event_id=?", (lead.event_id,)).fetchone()
        if row:
            if row["digest"] != digest:
                raise HTTPException(409, "Event ID already belongs to a different payload")
            return False
        # The CRM table is an intentional local stand-in, not an external CRM.
        con.execute("INSERT INTO crm_leads VALUES(?,?,?)", (lead.event_id, digest, data))
        con.execute("INSERT INTO outbox(event_id) VALUES(?)", (lead.event_id,))
        return True


def create_app(path: str, secret: str, clock=time.time) -> FastAPI:
    if len(secret) < 32:
        raise ValueError("LEAD_SECRET must have at least 32 characters")
    init(path)
    api = FastAPI(title="Telegram Lead Router", version="1.0.0")

    @api.get("/health")
    def health():
        return {"status": "ok"}

    @api.post("/webhook/lead")
    async def webhook(
        request: Request,
        x_timestamp: str = Header(default=""),
        x_signature: str = Header(default=""),
    ):
        if not (x_timestamp.isascii() and x_timestamp.isdecimal() and len(x_timestamp) <= 12
                and abs(clock() - int(x_timestamp)) <= WINDOW):
            raise HTTPException(401, "Invalid or expired signature")
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > LIMIT:
                raise HTTPException(413, "Request too large")
            raw.extend(part)
        expected = signature(secret, x_timestamp, bytes(raw))
        if not (len(x_signature) == 64 and x_signature.isascii()
                and hmac.compare_digest(x_signature, expected)):
            raise HTTPException(401, "Invalid or expired signature")
        try:
            lead = Lead.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(422, "Invalid lead fields") from None
        from starlette.concurrency import run_in_threadpool
        created = await run_in_threadpool(ingest, path, lead)
        return JSONResponse({"event_id": lead.event_id, "status": "queued" if created else "duplicate"},
                            status_code=201 if created else 200)

    return api


def configured_app() -> FastAPI:
    return create_app(os.getenv("LEAD_DB", "data/demo.sqlite3"), os.environ["LEAD_SECRET"])
