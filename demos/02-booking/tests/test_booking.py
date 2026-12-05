from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from booking import BookingError, Store


class BookingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "test.sqlite")
        self.now = datetime(2030, 4, 1, 7, tzinfo=timezone.utc)
        self.first = self.store.add_slot(self.now + timedelta(hours=4))
        self.second = self.store.add_slot(self.now + timedelta(hours=48))

    def test_double_booking_prevented_under_concurrency(self):
        barrier = Barrier(8)

        def reserve(user):
            barrier.wait(timeout=5)
            try:
                self.store.book(user, self.first, self.now)
                return True
            except BookingError:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(reserve, range(1, 9))).count(True), 1)
        self.assertEqual([x["id"] for x in self.store.available(self.now)], [self.second])

    def test_cancel_releases_slot(self):
        booking = self.store.book(1, self.first, self.now)
        self.store.cancel(1, booking, self.now)
        self.assertEqual(self.store.upcoming(1, self.now), [])
        self.assertIsInstance(self.store.book(2, self.first, self.now), int)

    def test_other_user_cannot_modify_booking(self):
        booking = self.store.book(1, self.first, self.now)
        with self.assertRaises(BookingError):
            self.store.cancel(2, booking, self.now)
        with self.assertRaises(BookingError):
            self.store.reschedule(2, booking, self.second, self.now)
        self.assertEqual(len(self.store.upcoming(1, self.now)), 1)

    def test_failed_reschedule_keeps_old_slot(self):
        booking = self.store.book(1, self.first, self.now)
        self.store.book(2, self.second, self.now)
        with self.assertRaises(BookingError):
            self.store.reschedule(1, booking, self.second, self.now)
        self.assertEqual(self.store.available(self.now), [])
        self.assertEqual(self.store.due(self.now)[0]["slot_id"], self.first)

    def test_reschedule_releases_old_slot_and_resets_reminder(self):
        booking = self.store.book(1, self.first, self.now)
        self.store.mark_reminded(booking, self.first)
        self.store.reschedule(1, booking, self.second, self.now)
        self.assertEqual([x["id"] for x in self.store.available(self.now)], [self.first])
        self.assertEqual(self.store.due(self.now), [])
        self.assertEqual(self.store.due(self.now + timedelta(hours=24))[0]["id"], booking)

    def test_past_slot_not_bookable(self):
        past = self.store.add_slot(self.now - timedelta(seconds=1))
        with self.assertRaises(BookingError):
            self.store.book(1, past, self.now)
        self.assertNotIn(past, [x["id"] for x in self.store.available(self.now)])

    def test_reminder_acknowledgement_is_slot_specific(self):
        booking = self.store.book(1, self.first, self.now)
        self.store.mark_reminded(booking, self.second)
        self.assertEqual(self.store.due(self.now)[0]["id"], booking)
        self.store.mark_reminded(booking, self.first)
        self.assertEqual(self.store.due(self.now), [])

    def test_cancelled_and_past_bookings_not_reminded(self):
        booking = self.store.book(1, self.first, self.now)
        self.assertEqual(self.store.due(self.now + timedelta(hours=4)), [])
        self.store.cancel(1, booking, self.now)
        self.assertEqual(self.store.due(self.now), [])
