"""Rule-based stand-ins used when there is no Gemini key, and in the tests."""
import re
from collections import Counter

from .search import words


def topics(chunks: list[tuple[int, str]]) -> list[tuple[str, str]]:
    counts: Counter[str] = Counter()
    spelling: dict[str, str] = {}
    for _, text in chunks:
        for raw in re.findall(r"[^\W\d_]{5,}", text):
            for word in words(raw):
                counts[word] += 1
                spelling.setdefault(word, raw)
    # Words a text keeps coming back to are usually what it is about.
    return [(spelling[w].capitalize(), w) for w, _ in counts.most_common(8)]


def question(topic: str, probing: bool) -> str:
    if probing:
        return f"You left something out. What else do your notes say about {topic.lower()}?"
    return f"In your own words, what do your notes say about {topic.lower()}?"


def key_points(topic: str, passages: list[dict]) -> list[str]:
    text = " ".join(p["text"] for p in passages[:1])
    sentences = [s.strip() for s in text.replace("\n", " ").split(". ") if len(s.split()) > 4]
    related = [s for s in sentences if set(words(topic)) & set(words(s))]
    return (related or sentences)[:3]


def mark(points: list[str], answer: str) -> tuple[int, list[str]]:
    said = set(words(answer))
    missed, total = [], 0.0
    for point in points:
        wanted = set(words(point))
        overlap = len(wanted & said) / max(len(wanted), 1)
        total += min(overlap / 0.6, 1)
        if overlap < 0.35:
            missed.append(point)
    return round(10 * total / max(len(points), 1)), missed
