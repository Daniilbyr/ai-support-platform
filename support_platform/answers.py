from dataclasses import dataclass
import logging

import httpx

from .config import Settings
from .knowledge import KnowledgeBase

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Answer:
    text: str
    sources: list[str]


class AnswerService:
    def __init__(self, knowledge: KnowledgeBase, settings: Settings):
        self.knowledge = knowledge
        self.settings = settings

    def answer(self, question: str) -> Answer | None:
        hits = self.knowledge.search(question)
        if not hits:
            return None
        sources = [h.article.id for h in hits]
        context = "\n\n".join(f"[{h.article.id}] {h.article.title}\n{h.article.text}" for h in hits)
        yandex = bool(self.settings.yandex_folder_id and self.settings.yandex_api_key)
        if not self.settings.llm_url and not yandex:
            return Answer(context, sources)
        headers = {}
        url = self.settings.llm_url
        model = self.settings.llm_model
        if yandex:
            url = "https://ai.api.cloud.yandex.net/v1/chat/completions"
            model = f"gpt://{self.settings.yandex_folder_id}/{self.settings.yandex_model}"
            headers["Authorization"] = f"Api-Key {self.settings.yandex_api_key}"
            headers["OpenAI-Project"] = self.settings.yandex_folder_id
        elif self.settings.llm_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_key}"
        try:
            response = httpx.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "max_tokens": 500,
                    "messages": [
                        {"role": "system", "content": "Отвечай по предоставленным материалам. "
                         "Указывай идентификаторы источников в квадратных скобках. "
                         "Если ответа нет, предложи обратиться к оператору."},
                        {"role": "user", "content": f"Материалы:\n{context}\n\nВопрос: {question}"},
                    ],
                },
                timeout=30,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("Unexpected model response")
            result = content.strip()
            return Answer(result, sources) if result else None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            log.warning("Model response unavailable; returning retrieved articles")
            return Answer(context, sources)
