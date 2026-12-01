"""Versioned append-only session event payloads."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

EventType = Literal[
    "user_message",
    "assistant_message",
    "tool_call",
    "tool_result",
    "task_started",
    "task_completed",
    "checkpoint_created",
]


class SessionEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str
    session_id: str
    sequence: int
    run_id: str
    kind: EventType
    payload: dict[str, object]
    created_at: str
    version: int = 1
