"""Telegram demo workflow. No polling or process-local conversation state."""

from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

MSK = timezone(timedelta(hours=3))
HOURS = (10, 12, 15, 17)
ARTICLES = json.loads(Path(__file__).with_name("knowledge.json").read_text(encoding="utf-8"))
WELCOME = ("Здравствуйте! Это демо AI Support Platform на примере студии «Маяк». "
           "Задайте вопрос или выберите действие ниже.")
MENU = [
    [("Записаться на консультацию", "days")],
    [("Мои записи", "bookings"), ("Позвать администратора", "handoff")],
    [("Примеры вопросов", "examples")],
]


def markup(rows):
    return {"inline_keyboard": [
        [{"text": label, "callback_data": "demo:" + value} for label, value in row] for row in rows
    ]}


def days(now):
    today = now.astimezone(MSK).date()
    return [today + timedelta(days=n) for n in range(1, 8)
            if (today + timedelta(days=n)).weekday() < 5]


def question_answer(text):
    words = set(re.findall(r"\w+", text.casefold()))
    ranked = []
    for article in ARTICLES:
        title = set(re.findall(r"\w+", article["title"].casefold()))
        body = set(re.findall(r"\w+", article["text"].casefold()))
        score = 2 * len(words & title) + len(words & body)
        if score:
            ranked.append((score, article))
    if not ranked:
        return "Не нашёл подходящей статьи. Можно позвать администратора."
    article = max(ranked, key=lambda item: item[0])[1]
    answer = article["text"] + "\n\nИсточник · " + article["title"]
    key = os.getenv("YANDEX_API_KEY", "")
    folder = os.getenv("YANDEX_FOLDER_ID", "")
    if key and folder:
        payload = {
            "model": "gpt://" + folder + "/" + os.getenv("YANDEX_MODEL", "yandexgpt/latest"),
            "max_tokens": 500,
            "messages": [
                {"role": "system", "content": "Ответь кратко по материалу студии. Не выдумывай факты."},
                {"role": "user", "content": "Материал: " + article["text"] + "\nВопрос: " + text},
            ],
        }
        request = Request("https://ai.api.cloud.yandex.net/v1/chat/completions",
                          data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json", "Authorization": "Api-Key " + key,
                                   "OpenAI-Project": folder}, method="POST")
        try:
            with urlopen(request, timeout=20) as response:
                content = json.load(response)["choices"][0]["message"]["content"]
            if isinstance(content, str) and content.strip():
                return content.strip() + "\n\nИсточник · " + article["title"]
        except Exception:
            # The article remains available when model generation fails.
            pass
    return answer


def handle(update, store, send, operator_id, now=None, answer=question_answer):
    now = now or datetime.now(MSK)
    callback = update.get("callback_query")
    message = callback.get("message", {}) if callback else update.get("message", {})
    chat = message.get("chat", {})
    if chat.get("type") != "private" or "id" not in chat:
        return
    chat_id = str(chat["id"])
    text = message.get("text", "") if not callback else ""
    command = text.split(maxsplit=2)
    operator_command = (not callback and command and
                        command[0].split("@")[0] in ("/reply", "/close"))
    if operator_command:
        if chat_id != operator_id or len(command) < 2 or not command[1].isdigit():
            return
        chat_id = command[1]
    update_id = str(update["update_id"])
    old = store.read(chat_id)
    generated = None
    today = now.astimezone(timezone.utc).date().isoformat()
    below_limit = old.get("day") != today or old.get("count", 0) < 10
    if (text and not text.startswith("/") and not callback and chat_id != operator_id
            and below_limit and old.get("mode", "bot") == "bot" and update_id not in old.get("seen", [])):
        generated = answer(text)

    def apply(state):
        seen = state.setdefault("seen", [])
        out = state.setdefault("outbox", [])
        if update_id in seen:
            return list(out)
        seen.append(update_id)
        del seen[:-128]
        history = state.setdefault("history", [])
        bookings = state.setdefault("bookings", [])
        index = 0

        def emit(method, **params):
            nonlocal index
            out.append({"id": update_id + ":" + str(index), "method": method, "params": params})
            index += 1

        def say(body, rows=MENU, target=chat_id):
            params = {"chat_id": target, "text": body}
            if rows:
                params["reply_markup"] = markup(rows)
            emit("sendMessage", **params)

        def edit(body, rows=MENU):
            emit("editMessageText", chat_id=chat_id, message_id=message["message_id"],
                 text=body, reply_markup=markup(rows))

        def remember(role, body):
            history.append(role + ": " + body[:1000])
            del history[:-6]

        back = [[("В меню", "menu")]]
        if callback:
            emit("answerCallbackQuery", callback_query_id=callback["id"])
            value = callback.get("data", "")
            parts = value.split(":")
            action = parts[1] if len(parts) > 1 and parts[0] == "demo" else ""
            if action == "menu":
                edit(WELCOME)
            elif action == "examples":
                edit("Спросите, какие часы работы студии или как отменить запись.", back)
            elif action == "days":
                rows = [[(d.strftime("%d.%m"), "day:" + d.isoformat())] for d in days(now)]
                edit("Выберите день консультации. Время московское.", rows + back)
            elif action == "day" and len(parts) == 3:
                day = parts[2]
                if day in [d.isoformat() for d in days(now)]:
                    rows = [[(f"{hour:02}:00", "slot:" + day + ":" + str(hour))] for hour in HOURS]
                    edit("Выберите время по Москве.", rows + [[("К дням", "days")]])
                else:
                    edit("Этот день уже недоступен.", [[("К дням", "days")]])
            elif action == "slot" and len(parts) == 4:
                valid = parts[2] in [d.isoformat() for d in days(now)] and parts[3] in [str(h) for h in HOURS]
                if not valid:
                    edit("Время недоступно.", [[("К дням", "days")]])
                else:
                    slot = parts[2] + "T" + f"{int(parts[3]):02}:00:00+03:00"
                    if any(b["slot"] == slot for b in bookings):
                        edit("Вы уже записаны на это время.", MENU)
                    else:
                        number = state.get("next_booking", 1)
                        state["next_booking"] = number + 1
                        bookings.append({"id": number, "slot": slot})
                        edit("Готово! Запись №" + str(number) + " на " +
                             datetime.fromisoformat(slot).strftime("%d.%m.%Y в %H:%M МСК") + ".")
            elif action == "bookings":
                rows = [[("Отменить №" + str(b["id"]) + " · " +
                          datetime.fromisoformat(b["slot"]).strftime("%d.%m %H:%M"),
                          "cancel:" + str(b["id"]))] for b in bookings]
                edit("Ваши записи. Выберите запись для отмены." if rows else "У вас пока нет записей.", rows + back)
            elif action == "cancel" and len(parts) == 3 and parts[2].isdigit():
                found = next((b for b in bookings if b["id"] == int(parts[2])), None)
                if found:
                    bookings.remove(found)
                edit("Запись отменена." if found else "Запись не найдена.")
            elif action == "handoff":
                if not operator_id:
                    edit("Администратор пока не подключён.")
                elif state.get("mode") == "human":
                    edit("Вы уже общаетесь с администратором.")
                else:
                    state["mode"] = "human"
                    say("Обращение " + chat_id + "\n" + "\n".join(history) +
                        "\nОтвет: /reply " + chat_id + " текст\nЗакрыть: /close " + chat_id,
                        rows=None, target=operator_id)
                    edit("Передал обращение администратору. Можно продолжить писать сюда.")
            elif action == "menu":
                edit(WELCOME)
        elif operator_command:
            cmd = command[0].split("@")[0]
            if state.get("mode") != "human":
                say("Открытое обращение не найдено.", rows=None, target=operator_id)
            elif cmd == "/close":
                state["mode"] = "bot"
                say("Диалог с администратором завершён.", target=chat_id)
                say("Обращение закрыто.", rows=None, target=operator_id)
            elif len(command) == 3:
                remember("Администратор", command[2])
                say(command[2], target=chat_id)
                say("Ответ отправлен.", rows=None, target=operator_id)
            else:
                say("Формат: /reply chat_id текст", rows=None, target=operator_id)
        elif text.split("@")[0] in ("/start", "/menu"):
            say(WELCOME)
        elif text == "/myid":
            say("Ваш Telegram ID — " + chat_id + ".", rows=None)
        elif text == "/operator":
            if operator_id and state.get("mode") != "human":
                state["mode"] = "human"
                say("Обращение " + chat_id + "\n" + "\n".join(history) +
                    "\nОтвет: /reply " + chat_id + " текст", rows=None, target=operator_id)
            say("Передал обращение администратору." if operator_id else "Администратор пока не подключён.")
        elif text and chat_id != operator_id:
            remember("Клиент", text)
            if state.get("mode") == "human" and operator_id:
                say("Клиент " + chat_id + ": " + text, rows=None, target=operator_id)
            else:
                today = now.astimezone(timezone.utc).date().isoformat()
                if state.get("day") != today:
                    state["day"], state["count"] = today, 0
                if state.get("count", 0) >= 10:
                    say("Дневной лимит вопросов исчерпан. Попробуйте завтра.")
                else:
                    state["count"] = state.get("count", 0) + 1
                    reply = generated or "Не нашёл подходящей статьи. Можно позвать администратора."
                    remember("Ассистент", reply)
                    say(reply)
        return list(out)

    pending = store.change(chat_id, apply)
    for item in pending:
        send(item["method"], item["params"])

        def acknowledge(state, item_id=item["id"]):
            state["outbox"] = [x for x in state.get("outbox", []) if x["id"] != item_id]

        store.change(chat_id, acknowledge)
