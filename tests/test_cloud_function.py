import copy
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud_function"))
from app import days, handle, question_answer


class MemoryStore:
    def __init__(self):
        self.states = {}

    def read(self, chat_id):
        return copy.deepcopy(self.states.get(chat_id, {}))

    def change(self, chat_id, operation):
        state = self.read(chat_id)
        result = operation(state)
        self.states[chat_id] = state
        return result


class CloudDemoTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.sent = []
        self.now = datetime(2030, 6, 10, 12, tzinfo=timezone.utc)
        self.serial = 0

    def message(self, chat, text):
        self.serial += 1
        return {"update_id": self.serial, "message": {
            "chat": {"id": chat, "type": "private"}, "text": text, "message_id": self.serial}}

    def callback(self, chat, data):
        self.serial += 1
        return {"update_id": self.serial, "callback_query": {
            "id": str(self.serial), "data": "demo:" + data,
            "message": {"chat": {"id": chat, "type": "private"}, "message_id": 123}}}

    def run_update(self, update, send=None):
        handle(update, self.store, send or (lambda m, p: self.sent.append((m, p))),
               "900", now=self.now)

    def test_start_and_question(self):
        self.run_update(self.message(100, "/start"))
        self.assertEqual(self.sent[-1][0], "sendMessage")
        self.assertIn("inline_keyboard", self.sent[-1][1]["reply_markup"])
        self.run_update(self.message(100, "Часы работы студии"))
        self.assertIn("09:00", self.sent[-1][1]["text"])
        self.assertIn("Источник", question_answer("Часы работы"))

    def test_booking_and_cancel(self):
        day = days(self.now)[0].isoformat()
        self.run_update(self.callback(100, "slot:" + day + ":10"))
        self.assertEqual(len(self.store.read("100")["bookings"]), 1)
        self.run_update(self.callback(200, "cancel:1"))
        self.assertEqual(len(self.store.read("100")["bookings"]), 1)
        self.run_update(self.callback(100, "cancel:1"))
        self.assertEqual(self.store.read("100")["bookings"], [])

    def test_operator_handoff(self):
        self.run_update(self.callback(100, "handoff"))
        self.assertTrue(any(p.get("chat_id") == "900" for _, p in self.sent))
        self.run_update(self.message(900, "/reply 100 Добрый день"))
        self.assertTrue(any(p.get("text") == "Добрый день" for _, p in self.sent))
        self.run_update(self.message(900, "/close 100"))
        self.assertEqual(self.store.read("100")["mode"], "bot")

    def test_retry_preserves_outbox_and_deduplicates(self):
        update = self.message(100, "/start")
        def fail(method, params):
            raise RuntimeError("temporary failure")
        with self.assertRaises(RuntimeError):
            self.run_update(update, fail)
        self.assertTrue(self.store.read("100")["outbox"])
        self.run_update(update)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.store.read("100")["outbox"], [])
        self.run_update(update)
        self.assertEqual(len(self.sent), 1)

    def test_foreign_operator_command_is_ignored(self):
        self.run_update(self.callback(100, "handoff"))
        self.sent.clear()
        self.run_update(self.message(200, "/close 100"))
        self.assertEqual(self.store.read("100")["mode"], "human")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
