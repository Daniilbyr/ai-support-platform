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
        if not self.settings.llm_url:
            return Answer(context, sources)
        headers = {}
        if self.settings.llm_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_key}"
        try:
            response = httpx.post(
                self.settings.llm_url,
                headers=headers,
                json={
                    "model": self.settings.llm_model,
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
