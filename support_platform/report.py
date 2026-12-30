"""Aggregate recorded activity over a UTC date range."""

import argparse
from collections import Counter
from datetime import date, datetime, time, timezone

from sqlalchemy import distinct, func, select

from .config import Settings
from .db import Database, Event, Message


def midnight(day: date) -> str:
    return datetime.combine(day, time.min, tzinfo=timezone.utc).isoformat()


def report(db: Database, start: date, end: date, reported: str | None = None) -> str:
    """End is exclusive. Counts reflect stored records, not estimated business impact."""
    if end <= start:
        raise ValueError("End must be after start")
    lower, upper = midnight(start), midnight(end)
    with db.session() as session:
        messages = session.scalar(select(func.count()).select_from(Message).where(
            Message.role == "user", Message.created_at >= lower, Message.created_at < upper))
        chats = session.scalar(select(func.count(distinct(Message.chat_id))).where(
            Message.role == "user", Message.created_at >= lower, Message.created_at < upper))
        events = Counter(session.scalars(select(Event.kind).where(
            Event.created_at >= lower, Event.created_at < upper)))
    return (
        f"# Отчёт поддержки\n\n"
        f"Период UTC: {start} — {end} (конечная дата не включена).\n\n"
        "## Подтверждено записями системы\n\n"
        f"| Показатель | Значение |\n| --- | ---: |\n"
        f"| Чаты с входящими сообщениями | {chats or 0} |\n"
        f"| Входящие сообщения | {messages or 0} |\n"
        f"| Созданные записи | {events['booking_created']} |\n"
        f"| Отменённые записи | {events['booking_cancelled']} |\n"
        f"| Передачи оператору | {events['handoff_opened']} |\n\n"
        "## Заявлено\n\n"
        f"{reported or 'Сведения заказчика не добавлены.'}\n\n"
        "## Не проверено\n\n"
        "Этот отчёт не рассчитывает конверсию в оплату, экономию времени и влияние на выручку. "
        "События учитываются с момента подключения журнала событий.\n"
    )


def main():
    parser = argparse.ArgumentParser(description="Отчёт по сохранённым событиям")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--reported", help="Сведения, заявленные заказчиком")
    args = parser.parse_args()
    db = Database(Settings.from_env().database_url)
    try:
        print(report(db, args.start, args.end, args.reported))
    finally:
        db.engine.dispose()


if __name__ == "__main__":
    main()
