"""Tool contracts; handlers never enter provider request payloads."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ToolCategory(StrEnum):
    UTILITY = "utility"
    SEARCH = "search"
    WEB_FETCH = "web_fetch"
    DOCUMENT_READ = "document_read"
    FILE_SEARCH = "file_search"
    CODE_EXECUTION = "code_execution"


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    timeout_seconds: float = Field(default=30.0, gt=0, allow_inf_nan=False)
    max_attempts: int = Field(default=1, ge=1, le=10)
    backoff_seconds: float = Field(default=0.1, ge=0, le=60, allow_inf_nan=False)
    retry_safe: bool = False


class ExecutionContext(BaseModel):
    """Host-owned authority and operation identity; never parsed from model arguments."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    scope: str = Field(min_length=1)
    permissions: frozenset[str] = frozenset()
    idempotency_key: str | None = Field(default=None, min_length=1)


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    description: str = Field(min_length=1)
    parameters: dict[str, object]


@dataclass(frozen=True)
class RegisteredTool:
    definition: ToolDefinition
    handler: Callable[[dict[str, object]], Awaitable[str]]
    arguments_model: type[BaseModel] | None = None
    policy: ExecutionPolicy = ExecutionPolicy()
    required_permissions: frozenset[str] = frozenset()
    category: ToolCategory = ToolCategory.UTILITY
    # Assigned by Registry; a replacement must not reuse a previous execution record.
    generation: int = 0
    # Host bumps this stable revision when implementation semantics change.
    revision: str = "1"


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    ok: bool
    content: str
    error_code: str | None = None
    attempts: int | None = 0
    elapsed_seconds: float = 0.0
    cached: bool = False
