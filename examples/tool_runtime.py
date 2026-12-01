"""Offline demonstration: transient retry, replay, conflict and permission denial."""

import asyncio
import json
from dataclasses import asdict

from pydantic import BaseModel, ConfigDict

from agent_runtime.llm.models import ToolCall
from agent_runtime.tools.errors import TransientToolError
from agent_runtime.tools.executor import ToolExecutor
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import (
    ExecutionContext,
    ExecutionPolicy,
    RegisteredTool,
    ToolDefinition,
)


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    value: int


async def main() -> None:
    attempts = 0

    async def echo(arguments: dict[str, object]) -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TransientToolError("simulated temporary failure")
        return json.dumps(arguments)

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            ToolDefinition(name="echo", description="Echo a value", parameters={}),
            echo,
            arguments_model=Arguments,
            required_permissions=frozenset({"demo:echo"}),
            policy=ExecutionPolicy(max_attempts=2, retry_safe=True, backoff_seconds=0),
        )
    )
    executor = ToolExecutor(registry)
    authorized = ExecutionContext(
        scope="demo", idempotency_key="operation-1", permissions=frozenset({"demo:echo"})
    )
    for label, identifier, value, context in [
        ("retry then success", "1", 7, authorized),
        ("replay", "2", 7, authorized),
        ("conflict", "3", 8, authorized),
        ("denied", "4", 7, ExecutionContext(scope="demo", idempotency_key="operation-1")),
    ]:
        result = await executor.execute(
            ToolCall(call_id=identifier, name="echo", arguments_json=json.dumps({"value": value})),
            context=context,
        )
        print(label, json.dumps(asdict(result), ensure_ascii=False))
    print(f"Actual handler attempts: {attempts}")


if __name__ == "__main__":
    asyncio.run(main())
