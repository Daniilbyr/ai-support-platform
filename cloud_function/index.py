"""Entry point for the Yandex Cloud Functions Telegram trigger."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app import handle
from store import YdbStore

_store = None


def telegram(method, params):
    token = os.environ["BOT_TOKEN"]
    request = Request(
        "https://api.telegram.org/bot" + token + "/" + method,
        data=json.dumps(params, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=12) as response:
            data = json.load(response)
    except HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("description", "")
        except (ValueError, OSError):
            detail = ""
        if (method == "answerCallbackQuery" and exc.code == 400) or (
            method == "editMessageText" and "message is not modified" in detail.lower()
        ):
            return
        raise RuntimeError("Telegram request failed") from None
    except (URLError, TimeoutError, ValueError):
        raise RuntimeError("Telegram request failed") from None
    if not data.get("ok"):
        raise RuntimeError("Telegram request failed")


def handler(event, context):
    global _store
    if _store is None:
        _store = YdbStore()
    handle(event, _store, telegram, os.getenv("OPERATOR_CHAT_ID", ""))
    return {"statusCode": 200, "body": "ok"}
