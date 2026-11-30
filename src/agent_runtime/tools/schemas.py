"""Tool contracts; handlers never enter provider request payloads."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    description: str = Field(min_length=1)
    parameters: dict[str, object]


@dataclass(frozen=True)
class RegisteredTool:
    definition: ToolDefinition
    handler: Callable[[dict[str, object]], Awaitable[str]]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    ok: bool
    content: str
    error_code: str | None = None
