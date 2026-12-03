"""Deterministic lexical recall with relevance, count and byte limits."""

import json
import re

from agent_runtime.memory.store import MemoryStore


def _terms(text: str) -> set[str]:
    result = set(re.findall(r"[a-z0-9]+", text.casefold()))
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        result.update(run[i : i + 2] for i in range(max(1, len(run) - 1)))
    return result - {"the", "a", "is", "my", "i", "to", "and", "of", "for", "in"}


class MemoryRetriever:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def retrieve(
        self,
        user_id: str,
        query: str,
        *,
        limit: int = 5,
        min_score: float = 0.2,
        max_bytes: int = 3000,
    ) -> tuple[str, ...]:
        if limit < 0 or max_bytes < 0 or not 0 < min_score <= 1:
            raise ValueError("Invalid retrieval limits")
        terms = _terms(query)
        if not terms or not limit or not max_bytes:
            return ()
        ranked: list[tuple[float, float, str, str]] = []
        for record in self.store.list(user_id):
            score = len(terms & _terms(record.key + " " + record.content)) / len(terms)
            if score < min_score:
                continue
            text = json.dumps(
                {
                    "key": record.key,
                    "content": record.content,
                    "source_session_id": record.source_session_id,
                    "source_event_id": record.source_event_id,
                    "version": record.version,
                },
                ensure_ascii=False,
            )
            ranked.append((-score, -record.importance, record.key, text))
        selected: list[str] = []
        for _, _, _, text in sorted(ranked):
            size = len(text.encode())
            if size <= max_bytes:
                selected.append(text)
                max_bytes -= size
            if len(selected) == limit:
                break
        return tuple(selected)
