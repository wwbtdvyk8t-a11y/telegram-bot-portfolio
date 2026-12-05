"""Repeatable local journey, with synthetic chat IDs and an ephemeral database."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from booking import BookingError, Store, format_msk


def demo():
    now = datetime(2030, 4, 1, 7, tzinfo=timezone.utc)
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "demo.sqlite")
        first = store.add_slot(now + timedelta(hours=4))
        second = store.add_slot(now + timedelta(hours=6))
        print("Свободно:", ", ".join(format_msk(row["starts_at"]) for row in store.available(now)))
        reservation = store.book(101, first, now)
        print(f"Запись №{reservation} подтверждена.")
        try:
            store.book(202, first, now)
        except BookingError as exc:
            print("Повторная бронь:", exc)
        else:
            raise AssertionError("Double booking succeeded")
        store.reschedule(101, reservation, second, now)
        print("Перенос:", format_msk(store.upcoming(101, now)[0]["starts_at"]))
        reminder = store.due(now)[0]
        print("Подготовлено напоминание для записи №" + str(reminder["id"]))
        store.mark_reminded(reminder["id"], reminder["slot_id"])
        assert not store.due(now)
        store.cancel(101, reservation, now)
        assert len(store.available(now)) == 2
        print("Отмена подтверждена, время снова доступно.")


if __name__ == "__main__":
    demo()
