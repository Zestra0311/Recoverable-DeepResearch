"""Validated task graph and durable execution state."""

from enum import StrEnum
from typing import Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_runtime.core.state import LoopCheckpoint
from agent_runtime.llm.models import Message
from agent_runtime.tools.schemas import ToolResult


class Status(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"
    CANCELLED = "CANCELLED"


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    task_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    instruction: str = Field(min_length=1, max_length=8000)
    dependencies: tuple[str, ...] = ()


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    objective: str = Field(min_length=1, max_length=8000)
    tasks: tuple[Task, ...] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def graph(self) -> Self:
        ids = {task.task_id for task in self.tasks}
        if len(ids) != len(self.tasks):
            raise ValueError("Duplicate task ID")
        done: set[str] = set()
        for task in self.tasks:
            if len(set(task.dependencies)) != len(task.dependencies):
                raise ValueError("Duplicate dependency")
            if not set(task.dependencies) <= ids:
                raise ValueError("Unknown dependency")
        while len(done) < len(ids):
            ready = {t.task_id for t in self.tasks if set(t.dependencies) <= done} - done
            if not ready:
                raise ValueError("Cyclic dependencies")
            done.update(ready)
        return self


class JournalEntry(BaseModel):
    fingerprint: str
    attempts: int = 0
    result: ToolResult | None = None


class TaskProgress(BaseModel):
    status: Status = Status.PENDING
    attempts: int = 0
    loop: LoopCheckpoint | None = None
    output: str | None = None
    error: str | None = None
    executions: dict[str, JournalEntry] = Field(default_factory=dict)


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int = 1
    plan_id: str = Field(default_factory=lambda: uuid4().hex)
    session_id: str
    user_id: str
    plan: Plan
    tasks: dict[str, TaskProgress]
    history: tuple[Message, ...] = ()
    session_objective: str = ""
    constraints: tuple[str, ...] = ()
    memories: tuple[str, ...] = ()
    status: Status = Status.PENDING
    version: int = 0
    owner: str | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.schema_version != 1 or set(self.tasks) != {t.task_id for t in self.plan.tasks}:
            raise ValueError("Unsupported or inconsistent checkpoint")
        return self
