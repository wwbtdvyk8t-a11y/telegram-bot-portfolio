"""Aiogram transport. All blocking SQLite work runs off the event loop."""

import asyncio
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

from booking import BookingError, Store, format_msk, seed


log = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc)


def keys(rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data) for text, data in row] for row in rows
    ])


def router_for(store: Store, admin_id: int | None):
    router = Router()
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

    async def availability(message: Message, booking_id=None):
        slots = await asyncio.to_thread(store.available, now())
        if not slots:
            await message.answer("Нет свободного времени.")
            return
        markup = keys([[(format_msk(x["starts_at"]), f"pick:{booking_id or 0}:{x['id']}")] for x in slots])
        await message.answer("Выберите время консультации. Часовой пояс: Москва.", reply_markup=markup)

    @router.message(CommandStart())
    async def start(message: Message):
        await message.answer(
            "Демо записи на консультацию. Не присылайте личные данные. "
            "Для работы записи хранится только ID чата Telegram и выбранное время.\n"
            "/book — выбрать время\n/mine — посмотреть, перенести или отменить запись"
        )

    @router.message(Command("book"))
    async def book(message: Message):
        await availability(message)

    @router.message(Command("mine"))
    async def mine(message: Message):
        rows = await asyncio.to_thread(store.upcoming, message.chat.id, now())
        if not rows:
            await message.answer("У вас нет предстоящих записей.")
        for row in rows:
            bid = row["id"]
            await message.answer(f"Запись №{bid}: {format_msk(row['starts_at'])}", reply_markup=keys([
                [("Перенести", f"move:{bid}"), ("Отменить", f"cancel:{bid}")],
            ]))

    @router.callback_query(F.data.regexp(r"^(pick:\d+:\d+|move:\d+|cancel:\d+)$"))
    async def callback(query: CallbackQuery, bot: Bot):
        message = query.message
        if not isinstance(message, Message) or message.chat.id != query.from_user.id:
            await query.answer()
            return
        action, *ids = query.data.split(":")
        user_id = query.from_user.id
        bid = int(ids[0])
        if action == "move":
            await query.answer()
            await availability(message, bid)
            return
        try:
            if action == "cancel":
                await asyncio.to_thread(store.cancel, user_id, bid, now())
                result = f"Запись №{bid} отменена."
            else:
                slot_id = int(ids[1])
                if bid:
                    await asyncio.to_thread(store.reschedule, user_id, bid, slot_id, now())
                    result = f"Запись №{bid} перенесена. Новое время: /mine"
                else:
                    bid = await asyncio.to_thread(store.book, user_id, slot_id, now())
                    result = f"Запись №{bid} подтверждена. Детали: /mine"
        except BookingError as error:
            await query.answer(str(error), show_alert=True)
            return
        await query.answer()
        await message.answer(result)
        if admin_id is not None:
            try:
                await bot.send_message(admin_id, result)
            except Exception:
                log.warning("Не удалось уведомить администратора; запись сохранена")

    return router


async def reminders(bot: Bot, store: Store):
    while True:
        try:
            for row in await asyncio.to_thread(store.due, now()):
                try:
                    await bot.send_message(
                        row["user_id"], f"Напоминание: запись №{row['id']} — {format_msk(row['starts_at'])}."
                    )
                except Exception:
                    log.warning("Не удалось отправить напоминание; будет повтор")
                    continue
                await asyncio.to_thread(store.mark_reminded, row["id"], row["slot_id"])
        except Exception:
            log.warning("Не удалось выполнить проход напоминаний")
        await asyncio.sleep(60)


async def main():
    load_dotenv()
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise SystemExit("Задайте BOT_TOKEN в .env или запустите python demo.py без Telegram.")
    admin = os.environ.get("ADMIN_CHAT_ID")
    if admin and not admin.lstrip("-").isdigit():
        raise SystemExit("ADMIN_CHAT_ID должен быть числом.")
    path = Path(os.environ.get("BOOKING_DB", "data/booking.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    store = await asyncio.to_thread(Store, path)
    await asyncio.to_thread(seed, store, now())
    dp = Dispatcher()
    dp.include_router(router_for(store, int(admin) if admin else None))
    async with Bot(token) as bot:
        worker = asyncio.create_task(reminders(bot, store))
        try:
            await dp.start_polling(bot, close_bot_session=False)
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    asyncio.run(main())
