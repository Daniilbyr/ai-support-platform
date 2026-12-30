import asyncio
from datetime import datetime
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

from .config import Settings
from .runtime import build_service
from .services import SlotTaken, SupportService

log = logging.getLogger(__name__)


class BookingFlow(StatesGroup):
    waiting_for_time = State()


def dispatcher(service: SupportService, operator_id: str, daily_limit: int = 0) -> Dispatcher:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message):
        await message.answer("Здравствуйте! Задайте вопрос или используйте /book и /operator.")

    @dp.message(Command("operator"))
    async def handoff(message: Message, state: FSMContext):
        await state.clear()
        await asyncio.to_thread(service.handoff, str(message.chat.id))

    @dp.message(Command("reply", "close"))
    async def operator_command(message: Message):
        if str(message.chat.id) != operator_id:
            return
        parts = (message.text or "").split(maxsplit=2)
        if len(parts) < 2:
            await message.answer("Формат: /reply chat_id текст или /close chat_id")
            return
        command, chat_id = parts[0].split("@")[0], parts[1]
        if command == "/close":
            ok = await asyncio.to_thread(service.close_handoff, chat_id)
        elif len(parts) == 3:
            ok = await asyncio.to_thread(service.operator_reply, chat_id, parts[2])
        else:
            ok = False
        await message.answer("Готово." if ok else "Обращение не найдено или команда неполная.")

    @dp.message(Command("book"))
    async def book(message: Message, state: FSMContext):
        await state.set_state(BookingFlow.waiting_for_time)
        await message.answer("Введите дату и время с часовым поясом, например 2030-06-10T12:00:00+03:00.")

    @dp.message(Command("cancel"))
    async def cancel(message: Message, state: FSMContext):
        await state.clear()
        parts = (message.text or "").split()
        if len(parts) != 2 or not parts[1].isdigit():
            await message.answer("Для отмены записи: /cancel номер. Текущий ввод завершён.")
            return
        ok = await asyncio.to_thread(service.cancel, str(message.chat.id), int(parts[1]))
        await message.answer("Запись отменена." if ok else "Активная запись не найдена.")

    @dp.message(BookingFlow.waiting_for_time, F.text)
    async def booking_time(message: Message, state: FSMContext):
        try:
            starts = datetime.fromisoformat((message.text or "").strip())
            booking_id = await asyncio.to_thread(service.book, str(message.chat.id), "consultation", starts)
        except ValueError:
            await message.answer("Нужны дата, время и часовой пояс. Попробуйте ещё раз.")
            return
        except SlotTaken:
            await message.answer("Время занято. Выберите другое.")
            return
        await state.clear()
        await message.answer(f"Запись создана. Номер {booking_id}.")

    @dp.message(F.text)
    async def text_message(message: Message):
        if str(message.chat.id) != operator_id:
            await asyncio.to_thread(service.receive, str(message.chat.id), message.text or "", daily_limit)

    return dp


async def deliver(bot: Bot, service: SupportService):
    """Single-worker, at-least-once delivery of persisted messages."""
    while True:
        try:
            for item_id, target, body in await asyncio.to_thread(service.pending):
                try:
                    await bot.send_message(int(target), body)
                    await asyncio.to_thread(service.delivered, item_id)
                except Exception:
                    log.warning("Delivery failed for outbox item %s", item_id)
                    await asyncio.to_thread(service.retry_later, item_id)
        except Exception:
            log.exception("Outbox polling failed")
        await asyncio.sleep(3)


async def main():
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    if not settings.bot_token:
        raise RuntimeError("Set BOT_TOKEN before starting the bot")
    service = build_service(settings)
    bot = Bot(settings.bot_token)
    worker = asyncio.create_task(deliver(bot, service))
    try:
        await dispatcher(service, settings.operator_chat_id, settings.demo_daily_message_limit).start_polling(bot)
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        service.db.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
