"""Exercise the real SDK adapter, loop and tools over a deterministic fake HTTP boundary."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.client import OpenAICompatibleClient
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.builtin.datetime import datetime_tool
from agent_runtime.tools.registry import ToolRegistry

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def test_two_distinct_dependent_tools_through_sdk() -> None:
    requests: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        history = body["messages"]
        assert [item["function"]["name"] for item in body["tools"]] == ["datetime", "calculator"]
        if len(requests) == 1:
            name, call_id, arguments = "datetime", "time-1", {}
        elif len(requests) == 2:
            assert history[-2]["tool_calls"][0]["id"] == history[-1]["tool_call_id"] == "time-1"
            result = json.loads(history[-1]["content"])
            assert result["ok"]
            year = json.loads(result["content"])["year"]
            name, call_id, arguments = (
                "calculator",
                "calc-1",
                {"operation": "multiply", "a": year, "b": 12},
            )
        else:
            assert len(requests) == 3
            assert history[-2]["tool_calls"][0]["id"] == history[-1]["tool_call_id"] == "calc-1"
            result = json.loads(history[-1]["content"])
            assert json.loads(result["content"])["result"] == 24312
            return httpx.Response(
                200,
                json={
                    "id": "response-3",
                    "object": "chat.completion",
                    "created": 0,
                    "model": "test",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": "2026 × 12 = 24312"},
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "id": f"response-{len(requests)}",
                "object": "chat.completion",
                "created": 0,
                "model": "test",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": call_id,
                                    "type": "function",
                                    "function": {"name": name, "arguments": json.dumps(arguments)},
                                }
                            ],
                        },
                    }
                ],
            },
        )

    registry = ToolRegistry()
    registry.register(datetime_tool(lambda: datetime(2026, 12, 1, tzinfo=UTC)))
    registry.register(calculator_tool())
    async with AsyncOpenAI(
        api_key="test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
    ) as sdk:
        result = await AgentLoop(OpenAICompatibleClient(sdk, "test"), registry, max_steps=3).run(
            "Query the UTC year, then multiply it by 12 using calculator."
        )
    assert result.status == "completed"
    assert result.final_answer == "2026 × 12 = 24312"
    assert result.model_calls == len(requests) == 3
    assert [call.name for message in result.messages for call in message.tool_calls] == [
        "datetime",
        "calculator",
    ]
