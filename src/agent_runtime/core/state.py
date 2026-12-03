"""Run results and serializable loop continuation state."""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_runtime.llm.models import Message, ToolCall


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


class LoopCheckpoint(BaseModel):
    """Trusted runtime snapshot; pending calls survive interruption within a batch."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    messages: tuple[Message, ...]
    model_calls: int = Field(default=0, ge=0)
    max_steps: int = Field(default=8, gt=0)
    pending: tuple[ToolCall, ...] = ()
