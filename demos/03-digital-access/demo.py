"""Local demo and explicit CLI seeding; no web or Telegram write endpoint."""

import argparse
from pathlib import Path
import tempfile
import time
from uuid import uuid4

from access import AccessStore


def run_demo() -> None:
    with tempfile.TemporaryDirectory() as workdir:
        store = AccessStore(Path(workdir) / "showcase.sqlite3")
        event = ("demo-invoice-01", 101, 1000, 60)
        first = store.apply_demo_payment(*event)
        retry = store.apply_demo_payment(*event)
        next_grant = store.apply_demo_payment("demo-invoice-02", 101, 1030, 60)
        print(f"1. Тестовое событие: доступ выдан до t={first.expires_at}")
        print(f"2. Повтор события: {'применён' if retry.applied else 'пропущен'}")
        print(f"3. Продление: доступ до t={next_grant.expires_at}")
        print(f"4. До границы t=1119: {'активен' if store.active(101, 1119) else 'закрыт'}")
        print(f"5. На границе t=1120: {'активен' if store.active(101, 1120) else 'закрыт'}")
        print("Провайдер оплаты не подключён, деньги не списываются.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Стенд доступа к демоматериалу")
    commands = parser.add_subparsers(dest="command")
    seed = commands.add_parser("seed", help="Выдать демодоступ локальной командой")
    seed.add_argument("--db", default="access.sqlite3")
    seed.add_argument("--user-id", type=int, required=True)
    seed.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args()
    if args.command is None:
        run_demo()
        return
    try:
        grant = AccessStore(args.db).apply_demo_payment(
            "local-demo:" + uuid4().hex, args.user_id, int(time.time()), args.seconds
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Демодоступ выдан до Unix-времени {grant.expires_at}. Оплата не проводилась.")


if __name__ == "__main__":
    main()
