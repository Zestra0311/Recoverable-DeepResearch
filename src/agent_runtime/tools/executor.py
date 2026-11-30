"""Sequential execution boundary. Cancellation and process exits propagate."""

import json

from pydantic import ValidationError

from agent_runtime.llm.models import ToolCall
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolResult


def _reject_constant(value: str) -> None:
    raise ValueError("Nonstandard JSON numeric constant")


class ToolExecutor:
    def __init__(self, registry: ToolRegistry) -> None:
        self._registry = registry

    async def execute(self, call: ToolCall) -> ToolResult:
        try:
            tool = self._registry.get(call.name)
        except KeyError:
            return ToolResult(call.call_id, False, "Tool is not registered", "unknown_tool")
        try:
            arguments = json.loads(call.arguments_json, parse_constant=_reject_constant)
            if not isinstance(arguments, dict):
                raise ValueError("Arguments must be an object")
        except (ValueError, RecursionError):
            return ToolResult(
                call.call_id, False, "Arguments must be a JSON object", "invalid_json"
            )
        try:
            content = await tool.handler(arguments)
            if not isinstance(content, str) or not content.strip():
                raise TypeError("Tool must return a nonempty string")
            return ToolResult(call.call_id, True, content)
        except ValidationError:
            return ToolResult(
                call.call_id, False, "Arguments do not match the tool schema", "invalid_arguments"
            )
        except Exception:
            # Do not return arbitrary exception text: it may contain secrets or stack traces.
            return ToolResult(call.call_id, False, "Tool execution failed", "tool_error")
