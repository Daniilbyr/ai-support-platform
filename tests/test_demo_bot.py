from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from support_platform.answers import AnswerService
from support_platform.config import Settings
from support_platform.db import Base, Database
from support_platform.demo_bot import DemoAnswers, HOURS, MSK, demo_days, demo_slots, menu
from support_platform.knowledge import Article, KnowledgeBase
from support_platform.services import SupportService


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.kb = KnowledgeBase([Article("hours", "Часы работы", "Студия работает по будням.")])
        self.settings = Settings("", "", "", "", "", "", "")

    def test_menu_and_slots(self):
        days = demo_days(datetime(2030, 6, 10, 12, tzinfo=timezone.utc))
        self.assertTrue(days)
        self.assertTrue(all(day.weekday() < 5 for day in days))
        self.assertEqual([slot.hour for slot in demo_slots(days[0])], list(HOURS))
        self.assertTrue(all(slot.tzinfo == MSK for slot in demo_slots(days[0])))
        self.assertEqual(menu().inline_keyboard[0][0].callback_data, "demo:days")

    def test_demo_answer_uses_readable_source(self):
        answer = DemoAnswers(self.kb, self.settings).answer("часы работы")
        self.assertEqual(answer.text, "Студия работает по будням.")
        self.assertEqual(answer.sources, ["Часы работы"])
        self.assertIsNone(DemoAnswers(self.kb, self.settings).answer("xyz"))

    def test_active_bookings_are_scoped_to_chat(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database("sqlite:///" + (Path(directory) / "test.db").as_posix())
            try:
                Base.metadata.create_all(db.engine)
                service = SupportService(db, DemoAnswers(self.kb, self.settings))
                slot = demo_slots(demo_days(datetime(2030, 6, 10, tzinfo=timezone.utc))[0])[0]
                booking_id = service.book("100", "demo-consultation:100", slot)
                self.assertEqual(service.active_bookings("200"), [])
                self.assertEqual(service.active_bookings("100")[0][0], booking_id)
                service.cancel("100", booking_id)
                self.assertEqual(service.active_bookings("100"), [])
            finally:
                db.engine.dispose()

    @patch("support_platform.answers.httpx.post")
    def test_yandex_model_request(self, post):
        post.return_value.json.return_value = {"choices": [{"message": {"content": "По будням."}}]}
        settings = Settings("", "", "", "", "", "", "", yandex_folder_id="folder",
                            yandex_api_key="example", yandex_model="yandexgpt/latest")
        answer = AnswerService(self.kb, settings).answer("часы работы")
        self.assertEqual(answer.text, "По будням.")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://ai.api.cloud.yandex.net/v1/chat/completions")
        self.assertEqual(kwargs["json"]["model"], "gpt://folder/yandexgpt/latest")
        self.assertEqual(kwargs["headers"]["Authorization"], "Api-Key example")


if __name__ == "__main__":
    unittest.main()
