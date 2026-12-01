"""Explicit registration with stable ordering and no global registry."""

from dataclasses import replace

from agent_runtime.tools.permissions import is_allowed
from agent_runtime.tools.schemas import ExecutionContext, RegisteredTool, ToolDefinition


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}
        self._generation = 0

    def register(self, tool: RegisteredTool) -> None:
        name = tool.definition.name
        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")
        definition = tool.definition.model_copy(deep=True)
        if tool.arguments_model is not None:
            definition = ToolDefinition(
                name=name,
                description=definition.description,
                parameters=tool.arguments_model.model_json_schema(),
            )
        elif definition.parameters not in ({}, {"type": "object"}):
            raise ValueError("A constrained schema requires an arguments_model")
        self._generation += 1
        self._tools[name] = replace(
            tool,
            definition=definition,
            generation=self._generation,
            required_permissions=frozenset(tool.required_permissions),
        )

    def unregister(self, name: str) -> None:
        del self._tools[name]

    def get(self, name: str) -> RegisteredTool:
        tool = self._tools[name]
        return replace(tool, definition=tool.definition.model_copy(deep=True))

    def definitions(self, context: ExecutionContext | None = None) -> list[ToolDefinition]:
        return [
            tool.definition.model_copy(deep=True)
            for tool in self._tools.values()
            if context is None or is_allowed(tool, context)
        ]
