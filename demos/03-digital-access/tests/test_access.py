from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from access import AccessStore


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "access.sqlite3"
        self.store = AccessStore(self.path)

    def test_access_expires_at_exact_boundary_and_is_per_user(self):
        self.store.apply_demo_payment("p1", 10, 100, 30)
        self.assertTrue(self.store.active(10, 129))
        self.assertFalse(self.store.active(10, 130))
        self.assertFalse(self.store.active(11, 129))

    def test_duplicate_after_restart_is_not_a_renewal(self):
        self.assertTrue(self.store.apply_demo_payment("p1", 10, 100, 30).applied)
        retry = AccessStore(self.path).apply_demo_payment("p1", 10, 100, 30)
        self.assertFalse(retry.applied)
        self.assertEqual(retry.expires_at, 130)

    def test_event_id_with_changed_payload_is_rejected(self):
        self.store.apply_demo_payment("p1", 10, 100, 30)
        with self.assertRaises(ValueError):
            self.store.apply_demo_payment("p1", 11, 100, 30)
        self.assertIsNone(self.store.expiration(11))
        self.assertEqual(self.store.expiration(10), 130)

    def test_renewal_extends_existing_expiration_and_restarts_after_lapse(self):
        self.store.apply_demo_payment("p1", 10, 100, 30)
        self.assertEqual(self.store.apply_demo_payment("p2", 10, 110, 30).expires_at, 160)
        self.assertEqual(self.store.apply_demo_payment("p3", 10, 170, 30).expires_at, 200)

    def test_concurrent_retries_apply_once(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(lambda _: self.store.apply_demo_payment("p1", 10, 100, 30), range(12)))
        self.assertEqual(sum(r.applied for r in result), 1)
        self.assertEqual({r.expires_at for r in result}, {130})

    def test_invalid_duration_does_not_consume_event(self):
        with self.assertRaises(ValueError):
            self.store.apply_demo_payment("p1", 10, 100, 0)
        self.assertTrue(self.store.apply_demo_payment("p1", 10, 100, 30).applied)

    def test_offline_demo_entry_point(self):
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run(
            [sys.executable, "demo.py"], cwd=root, capture_output=True, text=True, check=True
        )
        self.assertIn("Повтор события: пропущен", run.stdout)
        self.assertIn("На границе t=1120: закрыт", run.stdout)


if __name__ == "__main__":
    unittest.main()
