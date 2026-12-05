"""Simulate a website backend; run only against a local test endpoint."""
import argparse
import json
import os
import time

import httpx

from app import signature

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", default="portfolio-test-001")
    args = parser.parse_args()
    payload = json.dumps({"event_id": args.event, "name": "Демо Клиент",
                          "contact": "sample@example.invalid", "subject": "Смета для демонстрации"},
                         ensure_ascii=False).encode()
    stamp = str(int(time.time()))
    response = httpx.post("http://127.0.0.1:8000/webhook/lead", content=payload, trust_env=False,
                          headers={"Content-Type": "application/json", "X-Timestamp": stamp,
                                   "X-Signature": signature(os.environ["LEAD_SECRET"], stamp, payload)})
    print(response.status_code, response.text)
    response.raise_for_status()
