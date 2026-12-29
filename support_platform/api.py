from datetime import datetime

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import text

from .config import Settings
from .runtime import build_service
from .services import SlotTaken, SupportService


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=3000)


class BookingRequest(BaseModel):
    chat_id: str = Field(min_length=1, max_length=40)
    resource: str = Field(default="consultation", min_length=1, max_length=100)
    starts_at: AwareDatetime


def create_app(service: SupportService | None = None) -> FastAPI:
    svc = service or build_service(Settings.from_env())
    app = FastAPI(title="AI Support Platform", version="0.1.0")

    @app.get("/health")
    def health():
        with svc.db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.post("/knowledge/search")
    def search(data: Question):
        return [{"id": hit.article.id, "title": hit.article.title, "score": hit.score}
                for hit in svc.answers.knowledge.search(data.question)]

    @app.post("/answers")
    def answer(data: Question):
        result = svc.answers.answer(data.question)
        return {"answer": result.text if result else None, "sources": result.sources if result else []}

    @app.post("/bookings", status_code=201)
    def book(data: BookingRequest):
        try:
            booking_id = svc.book(data.chat_id, data.resource, data.starts_at)
        except SlotTaken:
            raise HTTPException(409, "Slot already booked")
        return {"id": booking_id}

    @app.post("/bookings/{booking_id}/cancel")
    def cancel(booking_id: int, chat_id: str):
        if not svc.cancel(chat_id, booking_id):
            raise HTTPException(404, "Active booking not found")
        return {"status": "cancelled"}

    return app


app = create_app()
