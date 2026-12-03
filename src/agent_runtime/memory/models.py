"""Validated extraction candidates and durable memory records."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MemoryCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    category: Literal["preference", "goal", "fact", "experience"]
    key: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9_.-]+$")
    content: str = Field(min_length=1, max_length=1000)
    importance: float = Field(ge=0, le=1, allow_inf_nan=False)
    durable: bool = Field(strict=True)
    source_event_id: str = Field(min_length=1, max_length=128)
    evidence: str = Field(min_length=1, max_length=2000)


class MemoryRecord(MemoryCandidate):
    memory_id: str
    user_id: str
    source_session_id: str
    version: int = Field(ge=1)
    created_at: str
    updated_at: str


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[MemoryCandidate] = Field(max_length=20)


class MemoryConflictError(RuntimeError):
    """A different value or stale version needs explicit host resolution."""
