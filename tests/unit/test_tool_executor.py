import asyncio

import pytest

from agent_runtime.llm.models import ToolCall
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.executor import ToolExecutor
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import RegisteredTool, ToolDefinition

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize(
    ("name", "arguments", "code"),
    [
        ("missing", "{}", "unknown_tool"),
        ("calculator", "{", "invalid_json"),
        ("calculator", "[]", "invalid_json"),
        ("calculator", "null", "invalid_json"),
        ("calculator", '{"a":NaN}', "invalid_json"),
        ("calculator", "{}", "invalid_arguments"),
        ("calculator", '{"operation":"divide","a":1,"b":0}', "tool_error"),
    ],
)
async def test_errors_return_associated_results(name: str, arguments: str, code: str) -> None:
    registry = ToolRegistry()
    registry.register(calculator_tool())
    result = await ToolExecutor(registry).execute(
        ToolCall(call_id="original-id", name=name, arguments_json=arguments)
    )
    assert (result.call_id, result.ok, result.error_code) == ("original-id", False, code)


async def test_exception_redaction_and_cancellation() -> None:
    async def broken(arguments: dict[str, object]) -> str:
        raise RuntimeError("secret credential")

    async def cancelled(arguments: dict[str, object]) -> str:
        raise asyncio.CancelledError

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(ToolDefinition(name="broken", description="broken", parameters={}), broken)
    )
    registry.register(
        RegisteredTool(
            ToolDefinition(name="cancelled", description="cancelled", parameters={}), cancelled
        )
    )
    executor = ToolExecutor(registry)
    result = await executor.execute(ToolCall(call_id="1", name="broken", arguments_json="{}"))
    assert result.error_code == "tool_error"
    assert "secret" not in result.content
    with pytest.raises(asyncio.CancelledError):
        await executor.execute(ToolCall(call_id="2", name="cancelled", arguments_json="{}"))
