"""Ephemeral run state, without persistence or recovery semantics."""

from dataclasses import dataclass, field
from typing import Literal

from agent_runtime.llm.models import Message


@dataclass
class RunState:
    messages: list[Message] = field(default_factory=list)
    model_calls: int = 0


@dataclass(frozen=True)
class RunResult:
    status: Literal["completed", "max_steps", "failed"]
    final_answer: str | None
    messages: tuple[Message, ...]
    model_calls: int
    error_code: str | None = None
