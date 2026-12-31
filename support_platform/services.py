"""Transactional application operations shared by the API and Telegram worker."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from .answers import AnswerService
from .db import Booking, Conversation, Database, Event, Message, Outbox, utc_now


class SlotTaken(Exception):
    pass


def normalize_time(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone is required")
    return value.astimezone(timezone.utc).isoformat()


def conversation(session, chat_id: str) -> Conversation:
    item = session.get(Conversation, chat_id)
    if item is None:
        dialect = session.get_bind().dialect.name
        insert = sqlite_insert if dialect == "sqlite" else pg_insert
        session.execute(insert(Conversation).values(chat_id=chat_id, mode="bot")
                        .on_conflict_do_nothing(index_elements=["chat_id"]))
        item = session.get(Conversation, chat_id)
    if item is None:
        raise RuntimeError("Conversation could not be created")
    return item


def enqueue(session, target: str, body: str):
    session.add(Outbox(target=target, body=body[:4000]))


class SupportService:
    def __init__(self, db: Database, answers: AnswerService, operator_id: str = ""):
        self.db = db
        self.answers = answers
        self.operator_id = operator_id

    def receive(self, chat_id: str, body: str, daily_limit: int = 0):
        body = body[:3000]
        with self.db.session.begin() as session:
            chat = conversation(session, chat_id)
            if daily_limit > 0 and chat.mode == "bot":
                day_start = datetime.now(timezone.utc).replace(
                    hour=0, minute=0, second=0, microsecond=0
                ).isoformat()
                count = session.scalar(select(func.count()).select_from(Message).where(
                    Message.chat_id == chat_id, Message.role == "user",
                    Message.created_at >= day_start
                ))
                if count >= daily_limit:
                    enqueue(session, chat_id, "Дневной лимит вопросов демо исчерпан. Попробуйте завтра.")
                    return
            chat.updated_at = utc_now()
            session.add(Message(chat_id=chat_id, role="user", body=body))
            if chat.mode == "human":
                if self.operator_id:
                    enqueue(session, self.operator_id, f"Клиент {chat_id}: {body}")
                return
        # Model calls run outside the database transaction.
        answer = self.answers.answer(body)
        response = (f"{answer.text}\n\nИсточники: {', '.join(answer.sources)}"
                    if answer else "Не нашёл ответа. Для связи с оператором отправьте /operator.")
        with self.db.session.begin() as session:
            chat = conversation(session, chat_id)
            if chat.mode == "bot":
                session.add(Message(chat_id=chat_id, role="assistant", body=response[:4000]))
                enqueue(session, chat_id, response)

    def handoff(self, chat_id: str) -> bool:
        with self.db.session.begin() as session:
            chat = conversation(session, chat_id)
            if not self.operator_id:
                enqueue(session, chat_id, "Оператор пока не подключён.")
                return False
            if chat.mode == "human":
                enqueue(session, chat_id, "Обращение уже передано оператору.")
                return True
            chat.mode = "human"
            session.add(Event(chat_id=chat_id, kind="handoff_opened"))
            recent = list(session.scalars(select(Message).where(Message.chat_id == chat_id)
                                          .order_by(Message.id.desc()).limit(6)))
            context = "\n".join(f"{m.role}: {m.body}" for m in reversed(recent))
            enqueue(session, self.operator_id,
                    f"Обращение {chat_id}\n{context}\nОтвет: /reply {chat_id} текст\nЗавершить: /close {chat_id}")
            enqueue(session, chat_id, "Обращение передано оператору.")
            return True

    def operator_reply(self, chat_id: str, body: str) -> bool:
        with self.db.session.begin() as session:
            chat = session.get(Conversation, chat_id)
            if chat is None or chat.mode != "human":
                return False
            session.add(Message(chat_id=chat_id, role="operator", body=body[:3000]))
            enqueue(session, chat_id, body)
            return True

    def close_handoff(self, chat_id: str) -> bool:
        with self.db.session.begin() as session:
            chat = session.get(Conversation, chat_id)
            if chat is None or chat.mode != "human":
                return False
            chat.mode = "bot"
            session.add(Event(chat_id=chat_id, kind="handoff_closed"))
            enqueue(session, chat_id, "Диалог с оператором завершён. Можно задать новый вопрос.")
            return True

    def book(self, chat_id: str, resource: str, starts_at: datetime) -> int:
        start = normalize_time(starts_at)
        try:
            with self.db.session.begin() as session:
                conversation(session, chat_id)
                booking = Booking(chat_id=chat_id, resource=resource, starts_at=start, active=True)
                session.add(booking)
                session.flush()
                session.add(Event(chat_id=chat_id, kind="booking_created"))
                return booking.id
        except IntegrityError as exc:
            raise SlotTaken from exc

    def cancel(self, chat_id: str, booking_id: int) -> bool:
        with self.db.session.begin() as session:
            item = session.get(Booking, booking_id)
            if item is None or item.chat_id != chat_id or not item.active:
                return False
            item.active = False
            session.add(Event(chat_id=chat_id, kind="booking_cancelled"))
            return True

    def active_bookings(self, chat_id: str) -> list[tuple[int, str]]:
        with self.db.session() as session:
            rows = session.scalars(select(Booking).where(
                Booking.chat_id == chat_id, Booking.active == True
            ).order_by(Booking.starts_at))
            return [(row.id, row.starts_at) for row in rows]

    def pending(self) -> list[tuple[int, str, str]]:
        with self.db.session() as session:
            return [(m.id, m.target, m.body) for m in session.scalars(
                select(Outbox).where(Outbox.delivered == False, Outbox.next_attempt_at <= utc_now())
                .order_by(Outbox.id).limit(50))]

    def delivered(self, item_id: int):
        with self.db.session.begin() as session:
            item = session.get(Outbox, item_id)
            if item:
                item.delivered = True

    def retry_later(self, item_id: int):
        with self.db.session.begin() as session:
            item = session.get(Outbox, item_id)
            if item and not item.delivered:
                item.attempts += 1
                delay = min(300, 2 ** min(item.attempts, 9))
                item.next_attempt_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat()
