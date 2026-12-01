"""Host permissions and business keys cross the loop/tool boundary."""

import json
from collections.abc import Sequence

import pytest
from pydantic import BaseModel, ConfigDict

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.tools.errors import TransientToolError
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import (
    ExecutionContext,
    ExecutionPolicy,
    RegisteredTool,
    ToolDefinition,
)
from tests.fakes import FakeLLM

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.mark.parametrize("keys", [{"a": ""}, {"": "operation"}])
async def test_invalid_host_keys_fail_before_model_or_tools(keys: dict[str, str]) -> None:
    client = FakeLLM([])
    with pytest.raises(ValueError, match="nonempty"):
        await AgentLoop(client, ToolRegistry()).run("test", idempotency_keys=keys)
    assert client.requests == []


class EmptyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


@pytest.mark.parametrize("granted", [False, True])
async def test_loop_permissions_retries_and_host_keys(granted: bool) -> None:
    executions = 0

    async def tool(arguments: dict[str, object]) -> str:
        nonlocal executions
        executions += 1
        if executions == 1:
            raise TransientToolError
        return "saved"

    class Client:
        requests = 0

        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
        ) -> Message:
            self.requests += 1
            assert [t.name for t in tools] == (["save"] if granted else [])
            if self.requests == 1:
                return Message(
                    role="assistant",
                    tool_calls=tuple(
                        ToolCall(call_id=key, name="save", arguments_json="{}")
                        for key in ("a", "b")
                    ),
                )
            results = [json.loads(m.content or "") for m in messages if m.role == "tool"]
            if granted:
                assert [r["ok"] for r in results] == [True, True]
                assert [r["cached"] for r in results] == [False, True]
                assert [r["attempts"] for r in results] == [2, 2]
            else:
                assert [r["error_code"] for r in results] == ["permission_denied"] * 2
            return Message(role="assistant", content="done")

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            ToolDefinition(name="save", description="save", parameters={}),
            tool,
            arguments_model=EmptyArguments,
            required_permissions=frozenset({"write"}),
            policy=ExecutionPolicy(max_attempts=2, retry_safe=True, backoff_seconds=0),
        )
    )
    result = await AgentLoop(Client(), registry).run(
        "save",
        context=ExecutionContext(
            scope="operation", permissions=frozenset({"write"}) if granted else frozenset()
        ),
        idempotency_keys={"a": "same", "b": "same"},
    )
    assert result.status == "completed"
    assert executions == (2 if granted else 0)
