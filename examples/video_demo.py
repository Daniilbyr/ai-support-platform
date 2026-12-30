"""Local demonstration UI backed by the real support service."""

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from support_platform.answers import AnswerService
from support_platform.config import Settings
from support_platform.db import Base, Database
from support_platform.knowledge import KnowledgeBase
from support_platform.services import SlotTaken, SupportService

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def lifespan(app: FastAPI):
    with TemporaryDirectory() as directory:
        url = "sqlite:///" + (Path(directory) / "demo.db").as_posix()
        db = Database(url)
        Base.metadata.create_all(db.engine)
        settings = Settings(url, "", "", "900", "", "", "")
        app.state.service = SupportService(
            db, AnswerService(KnowledgeBase.load(str(ROOT / "data/demo_knowledge.json")), settings), "900"
        )
        try:
            yield
        finally:
            db.engine.dispose()


app = FastAPI(title="Local support demo", lifespan=lifespan)


class Action(BaseModel):
    kind: str
    text: str = ""


@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "examples/video_demo.html").read_text(encoding="utf-8")


@app.post("/action")
def action(data: Action):
    service = app.state.service
    result = ""
    try:
        if data.kind == "question":
            service.receive("100", data.text)
        elif data.kind == "book":
            booking_id = service.book("100", "consultation", datetime.fromisoformat(data.text))
            result = f"Запись №{booking_id} создана."
        elif data.kind == "handoff":
            service.handoff("100")
        elif data.kind == "reply":
            if not service.operator_reply("100", data.text):
                raise HTTPException(409, "Нет открытого обращения")
        elif data.kind == "close":
            service.close_handoff("100")
        else:
            raise HTTPException(400, "Неизвестное действие")
    except (ValueError, SlotTaken) as exc:
        raise HTTPException(400, "Не удалось создать запись") from exc
    messages = service.pending()
    for item_id, _, _ in messages:
        service.delivered(item_id)
    return {"messages": [{"target": target, "body": body} for _, target, body in messages], "result": result}
