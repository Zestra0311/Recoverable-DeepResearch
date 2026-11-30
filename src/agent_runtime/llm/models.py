"""Provider-independent messages. Tool arguments stay raw until execution."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    call_id: str = Field(min_length=1, pattern=r"\S")
    name: str = Field(min_length=1, pattern=r"\S")
    arguments_json: str


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        if self.role != "assistant" and self.tool_calls:
            raise ValueError("Only assistant messages may request tools")
        if self.role == "tool":
            if not self.tool_call_id or not self.tool_call_id.strip():
                raise ValueError("Tool messages require a call ID")
        elif self.tool_call_id is not None:
            raise ValueError("Only tool messages may reference a call ID")
        ids = [call.call_id for call in self.tool_calls]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate tool call IDs")
        if not self.tool_calls and (self.content is None or not self.content.strip()):
            raise ValueError("Messages without tool calls require nonempty content")
        return self
