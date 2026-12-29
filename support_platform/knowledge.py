"""BM25 retrieval over a versioned JSON knowledge base."""

from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

STOP_WORDS = frozenset("и в во на с со к по о об у из за для это как что ли мне мой the a an is of to".split())


def tokens(value: str) -> list[str]:
    return [t for t in re.findall(r"\w+", value.casefold()) if t not in STOP_WORDS]


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    text: str


@dataclass(frozen=True)
class Hit:
    article: Article
    score: float


class KnowledgeBase:
    def __init__(self, articles: list[Article]):
        if len({a.id for a in articles}) != len(articles):
            raise ValueError("Duplicate article ID")
        self.articles = articles
        self.docs = [Counter(tokens(a.title + " " + a.text)) for a in articles]
        self.average = sum(sum(d.values()) for d in self.docs) / max(len(self.docs), 1) or 1
        self.frequency = Counter(term for doc in self.docs for term in doc)

    @classmethod
    def load(cls, path: str) -> "KnowledgeBase":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Knowledge base must be an array")
        articles = []
        for row in data:
            if not isinstance(row, dict) or any(
                not isinstance(row.get(k), str) or not row[k].strip()
                for k in ("id", "title", "text")
            ):
                raise ValueError("Article needs id, title and text")
            articles.append(Article(row["id"], row["title"], row["text"]))
        return cls(articles)

    def search(self, query: str, limit: int = 3) -> list[Hit]:
        terms = set(tokens(query))
        hits = []
        n = len(self.docs)
        for article, doc in zip(self.articles, self.docs):
            length = sum(doc.values())
            score = 0.0
            for term in terms:
                tf = doc[term]
                if not tf:
                    continue
                idf = math.log(1 + (n - self.frequency[term] + 0.5) / (self.frequency[term] + 0.5))
                score += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / self.average))
            if score > 0:
                hits.append(Hit(article, score))
        return sorted(hits, key=lambda h: (-h.score, h.article.id))[:max(0, limit)]
