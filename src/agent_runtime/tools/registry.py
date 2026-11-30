"""Explicit registration with stable ordering and no global registry."""

from agent_runtime.tools.schemas import RegisteredTool, ToolDefinition


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        name = tool.definition.name
        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")
        # The caller must not mutate schemas after registration.
        self._tools[name] = RegisteredTool(tool.definition.model_copy(deep=True), tool.handler)

    def get(self, name: str) -> RegisteredTool:
        tool = self._tools[name]
        return RegisteredTool(tool.definition.model_copy(deep=True), tool.handler)

    def definitions(self) -> list[ToolDefinition]:
        return [tool.definition.model_copy(deep=True) for tool in self._tools.values()]
