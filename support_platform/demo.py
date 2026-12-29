"""Run a complete local scenario without Telegram or an external model."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from .answers import AnswerService
from .config import Settings
from .db import Base, Database
from .knowledge import KnowledgeBase
from .services import SupportService


def main():
    with TemporaryDirectory() as directory:
        url = "sqlite:///" + (Path(directory) / "demo.db").as_posix()
        settings = Settings(url, "data/knowledge.json", "", "900", "", "", "")
        db = Database(url)
        try:
            Base.metadata.create_all(db.engine)
            service = SupportService(db, AnswerService(KnowledgeBase.load(settings.knowledge_path), settings),
                                     settings.operator_chat_id)
            service.receive("100", "Часы работы")
            booking_id = service.book("100", "consultation",
                                      datetime.fromisoformat("2030-06-10T12:00:00+03:00"))
            service.handoff("100")
            service.operator_reply("100", "Добрый день! Проверю ваше обращение.")
            service.close_handoff("100")
            print(f"Создана запись: {booking_id}")
            print("Исходящие сообщения:")
            for _, target, body in service.pending():
                print(f"\nЧат {target}: {body}")
        finally:
            db.engine.dispose()


if __name__ == "__main__":
    main()
