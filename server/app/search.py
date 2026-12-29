"""Hybrid search over one document: BM25 for exact terms, embeddings for meaning."""
import math
import re
from collections import Counter
from functools import lru_cache

import numpy as np
from sqlalchemy import select

from . import llm
from .db import Chunk, SessionLocal

STOPWORDS = set(
    "a an and are as at be been but by can did do does for from had has have how i if in into is it "
    "its me my not of on or our so than that the their them then there these they this to was we were "
    "what when where which who why will with would you your explain describe tell about".split()
)


def words(text: str) -> list[str]:
    found = re.findall(r"[^\W_]+", text.lower())
    # Crude plural folding is enough to match "locks" with "lock".
    return [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        for w in found if w not in STOPWORDS
    ]


class Index:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.counts = [Counter(words(c.text)) for c in chunks]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.mean_length = sum(self.lengths) / max(len(chunks), 1) or 1
        self.spread = Counter(w for c in self.counts for w in c)
        has_vectors = chunks and all(c.vector for c in chunks)
        self.vectors = (
            np.stack([np.frombuffer(c.vector, dtype=np.float32) for c in chunks]) if has_vectors else None
        )

    def by_keyword(self, query: str) -> list[int]:
        scores = {}
        for i, counts in enumerate(self.counts):
            score = 0.0
            for word in set(words(query)):
                tf = counts[word]
                if tf:
                    n = self.spread[word]
                    idf = math.log(1 + (len(self.chunks) - n + 0.5) / (n + 0.5))
                    score += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * self.lengths[i] / self.mean_length))
            if score:
                scores[i] = score
        return sorted(scores, key=scores.get, reverse=True)

    def by_meaning(self, query: str) -> list[int]:
        if self.vectors is None or not llm.online():
            return []
        similarity = self.vectors @ llm.embed([query], query=True)[0]
        return [int(i) for i in np.argsort(-similarity)]

    def search(self, query: str, limit: int = 5) -> list[dict]:
        # Reciprocal rank fusion: the two scores are on different scales, so
        # combine positions rather than values.
        fused = Counter()
        for ranking in (self.by_keyword(query), self.by_meaning(query)):
            for position, i in enumerate(ranking[:20]):
                fused[i] += 1 / (60 + position)
        return [
            {"page": self.chunks[i].page, "text": self.chunks[i].text}
            for i, _ in fused.most_common(limit)
        ]


@lru_cache(maxsize=16)
def index_for(document_id: int) -> Index:
    # Chunks never change once a document is ready, so caching is safe.
    with SessionLocal() as db:
        return Index(list(db.scalars(
            select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.id)
        )))


def search(document_id: int, query: str, limit: int = 5) -> list[dict]:
    return index_for(document_id).search(query, limit)


def as_prompt(passages: list[dict]) -> str:
    return "\n\n".join(f"[{n}] (page {p['page']})\n{p['text']}" for n, p in enumerate(passages, 1))
