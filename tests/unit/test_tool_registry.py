import pytest

from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import RegisteredTool, ToolDefinition


async def handler(arguments: dict[str, object]) -> str:
    return "ok"


def test_registration_lookup_and_schema_isolation() -> None:
    registry = ToolRegistry()
    definition = ToolDefinition(name="sample", description="sample", parameters={"type": "object"})
    registry.register(RegisteredTool(definition, handler))
    definition.parameters["type"] = "string"
    assert registry.get("sample").handler is handler
    assert registry.definitions()[0].parameters == {"type": "object"}
    registry.definitions()[0].parameters.clear()
    registry.get("sample").definition.parameters.clear()
    assert registry.definitions()[0].parameters == {"type": "object"}
    assert "handler" not in registry.definitions()[0].model_dump()


def test_duplicate_and_missing_tools() -> None:
    registry = ToolRegistry()
    tool = RegisteredTool(
        ToolDefinition(name="sample", description="sample", parameters={}), handler
    )
    registry.register(tool)
    with pytest.raises(ValueError, match="already registered"):
        registry.register(tool)
    with pytest.raises(KeyError):
        registry.get("missing")
    assert ToolRegistry().definitions() == []
