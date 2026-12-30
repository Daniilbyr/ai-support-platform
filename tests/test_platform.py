import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from support_platform.answers import AnswerService
from support_platform.api import create_app
from support_platform.config import Settings
from support_platform.db import Base, Conversation, Database, Event, Message, Outbox
from support_platform.knowledge import Article, KnowledgeBase
from support_platform.services import SlotTaken, SupportService
from support_platform.report import report


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        url = "sqlite:///" + (Path(self.temp.name) / "test.db").as_posix()
        self.db = Database(url)
        Base.metadata.create_all(self.db.engine)
        settings = Settings(url, "", "", "900", "", "", "")
        kb = KnowledgeBase([
            Article("hours", "Часы работы", "Работаем по будням."),
            Article("booking", "Запись", "Запись на консультацию."),
        ])
        self.service = SupportService(self.db, AnswerService(kb, settings), "900")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.db.engine.dispose)

    def test_search_ranks_relevant_article(self):
        hits = self.service.answers.knowledge.search("часы работы")
        self.assertEqual(hits[0].article.id, "hours")

    def test_no_match(self):
        self.assertIsNone(self.service.answers.answer("xyz"))

    def test_demo_daily_question_limit(self):
        self.service.receive("100", "часы работы", daily_limit=1)
        self.service.receive("100", "запись", daily_limit=1)
        self.service.receive("200", "запись", daily_limit=1)
        with self.db.session() as session:
            self.assertEqual(session.query(Message).filter_by(chat_id="100", role="user").count(), 1)
            self.assertEqual(session.query(Message).filter_by(chat_id="200", role="user").count(), 1)
            self.assertTrue(any("лимит" in item.body for item in session.query(Outbox)))

    def test_answer_has_sources(self):
        answer = self.service.answers.answer("часы работы")
        self.assertEqual(answer.sources, ["hours"])

    def test_handoff_and_return_to_bot(self):
        self.service.receive("100", "часы работы")
        self.assertTrue(self.service.handoff("100"))
        self.service.receive("100", "нужен оператор")
        self.assertTrue(self.service.operator_reply("100", "Здравствуйте"))
        self.assertTrue(self.service.close_handoff("100"))
        self.assertFalse(self.service.operator_reply("100", "Поздний ответ"))
        with self.db.session() as session:
            roles = [m.role for m in session.query(Message).order_by(Message.id)]
            self.assertEqual(roles, ["user", "assistant", "user", "operator"])
            self.assertGreaterEqual(session.query(Outbox).count(), 5)

    def test_booking_collision_and_cancel(self):
        start = datetime.fromisoformat("2030-06-10T12:00:00+03:00")
        booking_id = self.service.book("100", "consultation", start)
        with self.assertRaises(SlotTaken):
            self.service.book("200", "consultation", datetime.fromisoformat("2030-06-10T09:00:00+00:00"))
        self.assertFalse(self.service.cancel("200", booking_id))
        self.assertTrue(self.service.cancel("100", booking_id))
        self.assertGreater(self.service.book("200", "consultation", start), 0)

    def test_timezone_required(self):
        with self.assertRaises(ValueError):
            self.service.book("100", "consultation", datetime(2030, 6, 10, 12))

    def test_api(self):
        with TestClient(create_app(self.service)) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            response = client.post("/answers", json={"question": "часы работы"})
            self.assertEqual(response.json()["sources"], ["hours"])
            data = {"chat_id": "100", "starts_at": "2030-06-10T12:00:00+03:00"}
            booking = client.post("/bookings", json=data)
            self.assertEqual(booking.status_code, 201)
            self.assertEqual(client.post("/bookings", json=data).status_code, 409)
            self.assertEqual(client.post(f"/bookings/{booking.json()['id']}/cancel",
                                         params={"chat_id": "100"}).status_code, 200)

    def test_duplicate_article_ids(self):
        with self.assertRaises(ValueError):
            KnowledgeBase([Article("x", "A", "B"), Article("x", "C", "D")])

    def test_outbox_retry_and_delivery(self):
        self.service.handoff("100")
        pending = self.service.pending()
        self.assertEqual(len(pending), 2)
        self.service.retry_later(pending[0][0])
        self.assertEqual(len(self.service.pending()), 1)
        self.service.delivered(pending[1][0])
        self.assertEqual(self.service.pending(), [])

    @patch("support_platform.answers.httpx.post")
    def test_model_failure_returns_sources(self, post):
        import httpx

        post.side_effect = httpx.ConnectError("unavailable")
        settings = Settings("", "", "", "", "https://example.invalid/chat", "demo", "")
        answer = AnswerService(self.service.answers.knowledge, settings).answer("часы работы")
        self.assertEqual(answer.sources, ["hours"])
        self.assertIn("Работаем по будням", answer.text)

    def test_report_uses_half_open_utc_period(self):
        with self.db.session.begin() as session:
            session.add(Conversation(chat_id="100"))
            session.flush()
            session.add(Message(chat_id="100", role="user", body="Вопрос",
                                created_at="2030-06-10T00:00:00+00:00"))
            session.add(Event(chat_id="100", kind="booking_created",
                              created_at="2030-06-17T00:00:00+00:00"))
        result = report(self.db, date(2030, 6, 10), date(2030, 6, 17))
        self.assertIn("| Входящие сообщения | 1 |", result)
        self.assertIn("| Созданные записи | 0 |", result)
        self.assertIn("Со слов заказчика", report(self.db, date(2030, 6, 10), date(2030, 6, 17),
                                                 "Со слов заказчика"))
        with self.assertRaises(ValueError):
            report(self.db, date(2030, 6, 17), date(2030, 6, 10))


if __name__ == "__main__":
    unittest.main()
