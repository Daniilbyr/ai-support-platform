"""Telegram demo with native buttons and a fictional studio."""

import asyncio
from datetime import date, datetime, time, timedelta, timezone
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .answers import Answer, AnswerService
from .bot import deliver
from .config import Settings
from .db import Database
from .knowledge import KnowledgeBase
from .services import SlotTaken, SupportService

MSK = timezone(timedelta(hours=3))
HOURS = (10, 12, 15, 17)


class DemoAnswers(AnswerService):
    def answer(self, question: str) -> Answer | None:
        if self.settings.llm_url or (self.settings.yandex_folder_id and self.settings.yandex_api_key):
            return super().answer(question)
        hits = self.knowledge.search(question, limit=1)
        if not hits:
            return None
        article = hits[0].article
        return Answer(article.text, [article.title])


def demo_days(now: datetime) -> list[date]:
    today = now.astimezone(MSK).date()
    return [today + timedelta(days=n) for n in range(1, 8)
            if (today + timedelta(days=n)).weekday() < 5]


def demo_slots(day: date) -> list[datetime]:
    return [datetime.combine(day, time(hour), MSK) for hour in HOURS]


def keyboard(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=value) for label, value in row]
        for row in rows
    ])


def menu() -> InlineKeyboardMarkup:
    return keyboard([
        [("Записаться на консультацию", "demo:days")],
        [("Мои записи", "demo:bookings"), ("Позвать администратора", "demo:handoff")],
        [("Примеры вопросов", "demo:examples")],
    ])


def back() -> InlineKeyboardMarkup:
    return keyboard([[("В меню", "demo:menu")]])


def day_label(day: date) -> str:
    weekdays = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
    return f"{day:%d.%m} · {weekdays[day.weekday()]}"


def create_dispatcher(service: SupportService, operator_id: str, daily_limit: int) -> Dispatcher:
    dp = Dispatcher()
    welcome = ("Здравствуйте! Это демо AI Support Platform на примере студии «Маяк». Я помогу найти информацию "
               "или записаться на консультацию. Можно написать вопрос обычными словами.")

    @dp.message(CommandStart())
    @dp.message(Command("menu"))
    async def start(message: Message):
        await message.answer(welcome, reply_markup=menu())

    @dp.message(Command("myid"))
    async def my_id(message: Message):
        await message.answer(f"Ваш Telegram ID для настройки оператора — {message.chat.id}.")

    @dp.message(Command("reply", "close"))
    async def operator_command(message: Message):
        if str(message.chat.id) != operator_id:
            return
        parts = (message.text or "").split(maxsplit=2)
        if len(parts) < 2:
            await message.answer("Используйте /reply chat_id текст или /close chat_id.")
            return
        command, chat_id = parts[0].split("@")[0], parts[1]
        if command == "/close":
            ok = await asyncio.to_thread(service.close_handoff, chat_id)
        elif len(parts) == 3:
            ok = await asyncio.to_thread(service.operator_reply, chat_id, parts[2])
        else:
            ok = False
        await message.answer("Готово." if ok else "Открытое обращение не найдено.")

    @dp.callback_query(F.data.startswith("demo:"))
    async def navigate(call: CallbackQuery):
        await call.answer()
        if not isinstance(call.message, Message):
            return
        chat_id = str(call.message.chat.id)
        parts = (call.data or "").split(":")

        async def show(text: str, markup: InlineKeyboardMarkup):
            try:
                await call.message.edit_text(text, reply_markup=markup)
            except TelegramBadRequest as exc:
                if "message is not modified" not in str(exc):
                    raise

        now = datetime.now(MSK)
        if parts[1:] == ["menu"]:
            await show(welcome, menu())
        elif parts[1:] == ["examples"]:
            await show("Например, спросите меня, какие часы работы студии, "
                       "как записаться на консультацию или отменить запись.", back())
        elif parts[1:] == ["days"]:
            rows = [[(day_label(day), f"demo:day:{day.isoformat()}")] for day in demo_days(now)]
            await show("Выберите день консультации. Время укажем по Москве.",
                       keyboard(rows + [[("В меню", "demo:menu")]]))
        elif len(parts) == 3 and parts[1] == "day":
            try:
                day = date.fromisoformat(parts[2])
            except ValueError:
                return
            if day not in demo_days(now):
                await show("Этот день уже недоступен. Выберите другой.", keyboard([[("К дням", "demo:days")]]))
                return
            rows = [[(f"{slot:%H:%M}", f"demo:slot:{day.isoformat()}:{slot.hour}")]
                    for slot in demo_slots(day)]
            await show(f"{day_label(day)}. Выберите время по Москве.",
                       keyboard(rows + [[("К дням", "demo:days")]]))
        elif len(parts) == 4 and parts[1] == "slot":
            try:
                day = date.fromisoformat(parts[2])
                hour = int(parts[3])
                if day not in demo_days(now) or hour not in HOURS:
                    raise ValueError
                slot = datetime.combine(day, time(hour), MSK)
                booking_id = await asyncio.to_thread(service.book, chat_id, f"demo-consultation:{chat_id}", slot)
            except ValueError:
                await show("Это время уже недоступно. Выберите день заново.",
                           keyboard([[("К дням", "demo:days")]]))
                return
            except SlotTaken:
                await show("Это время уже занято. Выберите другое.",
                           keyboard([[("К дням", "demo:days")]]))
                return
            await show(f"Готово! Вы записаны на {slot:%d.%m.%Y} в {slot:%H:%M} МСК. "
                       f"Номер записи {booking_id}.", menu())
        elif parts[1:] == ["bookings"]:
            bookings = await asyncio.to_thread(service.active_bookings, chat_id)
            rows = []
            for booking_id, starts_at in bookings:
                slot = datetime.fromisoformat(starts_at).astimezone(MSK)
                rows.append([(f"Отменить {slot:%d.%m в %H:%M} · №{booking_id}",
                              f"demo:cancel:{booking_id}")])
            await show("Ваши записи. Для отмены выберите нужную." if rows else "У вас пока нет записей.",
                       keyboard(rows + [[("В меню", "demo:menu")]]))
        elif len(parts) == 3 and parts[1] == "cancel" and parts[2].isdigit():
            ok = await asyncio.to_thread(service.cancel, chat_id, int(parts[2]))
            await show("Запись отменена." if ok else "Активная запись не найдена.", menu())
        elif parts[1:] == ["handoff"]:
            ok = await asyncio.to_thread(service.handoff, chat_id)
            await show("Передаю разговор администратору." if ok else "Администратор пока не подключён.", menu())

    @dp.message(F.text)
    async def question(message: Message):
        if str(message.chat.id) != operator_id:
            await asyncio.to_thread(service.receive, str(message.chat.id), message.text or "", daily_limit)

    return dp


async def main():
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    if not settings.bot_token:
        raise RuntimeError("Set BOT_TOKEN before starting the demo")
    service = SupportService(
        Database(settings.database_url),
        DemoAnswers(KnowledgeBase.load(settings.knowledge_path), settings),
        settings.operator_chat_id,
    )
    bot = Bot(settings.bot_token)
    worker = asyncio.create_task(deliver(bot, service))
    try:
        await create_dispatcher(service, settings.operator_chat_id, settings.demo_daily_message_limit).start_polling(bot)
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        service.db.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
