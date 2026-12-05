"""Optional Telegram front end. Commands can only read entitlements."""

import asyncio
from datetime import datetime, timezone
import os
import time

from aiogram import Bot, Dispatcher
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from dotenv import load_dotenv

from access import AccessStore


async def main() -> None:
    load_dotenv()
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise SystemExit("Укажи BOT_TOKEN в локальном .env, не публикуй его.")
    store = AccessStore(os.environ.get("ACCESS_DB", "access.sqlite3"))
    bot = Bot(token)
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message):
        if message.chat.type != ChatType.PRIVATE or not message.from_user:
            return
        await message.answer(
            "Демо доступа к цифровому материалу. Реальные платежи отключены.\n"
            f"Ваш Telegram ID для локального демо: {message.from_user.id}.\n"
            "/status — срок доступа. /content — открыть демоматериал."
        )

    @dp.message(Command("status"))
    async def status(message: Message):
        if message.chat.type != ChatType.PRIVATE or not message.from_user:
            return
        expires = await asyncio.to_thread(store.expiration, message.from_user.id)
        if expires is None or expires <= int(time.time()):
            await message.answer("Доступ не активен или истёк. Оплаты в демо нет.")
            return
        formatted = datetime.fromtimestamp(expires, tz=timezone.utc).strftime("%d.%m.%Y %H:%M:%S UTC")
        await message.answer(f"Демодоступ активен до {formatted}.")

    @dp.message(Command("content"))
    async def content(message: Message):
        if message.chat.type != ChatType.PRIVATE or not message.from_user:
            return
        active = await asyncio.to_thread(store.active, message.from_user.id, int(time.time()))
        if active:
            await message.answer("Демоматериал: чек-лист запуска Telegram-бота — сценарий, тесты, инструкция.")
        else:
            await message.answer("Материал недоступен: демодоступ не активен или истёк.")

    # Polling closes the bot's HTTP session on shutdown.
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
