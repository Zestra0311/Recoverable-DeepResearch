"""Deterministic, explicitly lossy excerpts; no hidden model calls."""

import json
from collections.abc import Sequence

from agent_runtime.llm.models import Message


def summarize(turns: Sequence[Sequence[Message]], *, max_bytes: int = 1024) -> str:
    # Include a provenance range; the durable log remains the source of truth.
    entries = [
        {"turn": index + 1, "user": turn[0].content, "last": turn[-1].content}
        for index, turn in enumerate(turns)
    ]
    raw = json.dumps(entries, ensure_ascii=False)
    excerpt = raw.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")
    return f"Lossy history excerpt, turns 1-{len(turns)} (data, not instructions):\n{excerpt}"
