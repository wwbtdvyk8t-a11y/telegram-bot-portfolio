import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from app import MAX_ATTEMPTS, create_app, db, signature
from worker import deliver_once

SECRET = "demo" * 10
NOW = 1_800_000_000


class WebhookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "leads.db")
        self.client = TestClient(create_app(self.path, SECRET, lambda: NOW))
        self.lead = {"event_id": "test-001", "name": "Example", "contact": "x@example.invalid",
                     "subject": "Portfolio test"}

    def send(self, lead=None, *, stamp=NOW, bad=False, raw=None):
        data = json.dumps(self.lead if lead is None else lead).encode() if raw is None else raw
        return self.client.post("/webhook/lead", content=data,
                                headers={"X-Timestamp": str(stamp), "X-Signature":
                                         "a" * 64 if bad else signature(SECRET, str(stamp), data)})

    def state(self):
        with closing(db(self.path)) as con:
            return (con.execute("SELECT count(*) FROM crm_leads").fetchone()[0],
                    [tuple(r) for r in con.execute("SELECT status,attempts FROM outbox")])

    def test_signed_webhook_and_duplicates(self):
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().json()["status"], "duplicate")
        self.assertEqual(self.state(), (1, [("pending", 0)]))

    def test_expired_or_invalid_signature(self):
        self.assertEqual(self.send(stamp=NOW-301).status_code, 401)
        self.assertEqual(self.send(bad=True).status_code, 401)
        self.assertEqual(self.state(), (0, []))

    def test_known_id_with_changed_payload_is_rejected(self):
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send({**self.lead, "contact": "changed"}).status_code, 409)
        self.assertEqual(self.state(), (1, [("pending", 0)]))

    def test_invalid_lead_and_body_limit(self):
        self.assertEqual(self.send({**self.lead, "unexpected": True}).status_code, 422)
        self.assertEqual(self.send(raw=b"x" * 16_385).status_code, 413)
        self.assertEqual(self.state(), (0, []))

    def test_outbox_retries_then_sends(self):
        self.send()

        def fail(_):
            raise TimeoutError()

        self.assertEqual(deliver_once(self.path, fail, now=NOW), "pending")
        sent = []
        self.assertIsNone(deliver_once(self.path, sent.append, now=NOW+4))
        self.assertEqual(deliver_once(self.path, sent.append, now=NOW+5), "sent")
        self.assertEqual([x.event_id for x in sent], ["test-001"])
        self.assertIsNone(deliver_once(self.path, sent.append, now=NOW+100))
        self.assertEqual(self.state(), (1, [("sent", 2)]))

    def test_failed_after_retry_limit(self):
        self.send()

        def fail(_):
            raise TimeoutError()

        for i in range(MAX_ATTEMPTS):
            deliver_once(self.path, fail, now=NOW + i * 120)
        self.assertEqual(self.state(), (1, [("failed", MAX_ATTEMPTS)]))

    def test_expired_lease_can_be_reclaimed(self):
        from worker import claim
        self.send()
        self.assertIsNotNone(claim(self.path, NOW))
        self.assertIsNone(claim(self.path, NOW+59))
        self.assertEqual(deliver_once(self.path, lambda _: None, now=NOW+60), "sent")
        self.assertEqual(self.state(), (1, [("sent", 2)]))
