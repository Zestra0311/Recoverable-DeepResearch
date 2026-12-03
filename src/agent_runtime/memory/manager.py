"""Explicit extraction from completed user turns, separate from agent execution."""

import json
from dataclasses import dataclass

from agent_runtime.llm.models import Message
from agent_runtime.memory.extractor import MemoryExtractor
from agent_runtime.memory.models import MemoryCandidate, MemoryConflictError, MemoryRecord
from agent_runtime.memory.retriever import MemoryRetriever
from agent_runtime.memory.store import MemoryStore
from agent_runtime.session.repository import SessionRepository


@dataclass(frozen=True)
class LearningResult:
    stored: tuple[MemoryRecord, ...]
    conflicts: tuple[MemoryCandidate, ...]
    rejected: int


class MemoryManager:
    def __init__(
        self, store: MemoryStore, extractor: MemoryExtractor, *, min_importance: float = 0.6
    ) -> None:
        if not 0 <= min_importance <= 1:
            raise ValueError("Invalid importance threshold")
        self.store = store
        self.extractor = extractor
        self.retriever = MemoryRetriever(store)
        self.min_importance = min_importance

    async def learn(
        self,
        repository: SessionRepository,
        session_id: str,
        user_id: str,
        *,
        run_id: str | None = None,
    ) -> LearningResult:
        events = repository.events(session_id, user_id)
        completed = [
            e.run_id
            for e in events
            if e.kind == "task_completed" and e.payload.get("status") == "completed"
        ]
        selected = run_id if run_id is not None else (completed[-1] if completed else None)
        if selected not in completed:
            raise ValueError("Extraction requires a completed run")
        sources = {
            e.event_id: Message.model_validate_json(json.dumps(e.payload["message"])).content or ""
            for e in events
            if e.run_id == selected and e.kind == "user_message"
        }
        candidates = await self.extractor.extract(sources)
        if len(candidates) > 20:
            raise ValueError("Too many extraction candidates")
        stored: list[MemoryRecord] = []
        conflicts: list[MemoryCandidate] = []
        rejected = 0
        for candidate in candidates:
            if (
                not candidate.durable
                or candidate.importance < self.min_importance
                or candidate.source_event_id not in sources
                or candidate.evidence not in sources[candidate.source_event_id]
            ):
                rejected += 1
                continue
            try:
                stored.append(self.store.add(user_id, session_id, candidate))
            except MemoryConflictError:
                conflicts.append(candidate)
        return LearningResult(tuple(stored), tuple(conflicts), rejected)
