"""Generate a report using synthetic records in a temporary database."""

from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from support_platform.db import Base, Conversation, Database, Event, Message
from support_platform.report import report


def main():
    with TemporaryDirectory() as directory:
        db = Database("sqlite:///" + (Path(directory) / "example.db").as_posix())
        try:
            Base.metadata.create_all(db.engine)
            stamp = "2030-06-12T12:00:00+00:00"
            with db.session.begin() as session:
                for chat_id in ("demo-1", "demo-2", "demo-3", "demo-4"):
                    session.add(Conversation(chat_id=chat_id))
                session.flush()
                for chat_id in ("demo-1", "demo-1", "demo-2", "demo-3", "demo-4", "demo-4"):
                    session.add(Message(chat_id=chat_id, role="user", body="Тестовый вопрос", created_at=stamp))
                for chat_id, kind in (
                    ("demo-1", "booking_created"), ("demo-2", "booking_created"),
                    ("demo-3", "booking_created"), ("demo-3", "booking_cancelled"),
                    ("demo-2", "handoff_opened"), ("demo-4", "handoff_opened"),
                ):
                    session.add(Event(chat_id=chat_id, kind=kind, created_at=stamp))
            print("Демонстрационный пример. Все записи синтетические.\n")
            print(report(db, date(2030, 6, 10), date(2030, 6, 17)))
        finally:
            db.engine.dispose()


if __name__ == "__main__":
    main()
