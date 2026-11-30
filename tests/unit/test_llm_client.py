import json

import httpx
import pytest
from openai import AsyncOpenAI

from agent_runtime.core.exceptions import LLMError, LLMProtocolError
from agent_runtime.llm.client import OpenAICompatibleClient
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.tools.schemas import ToolDefinition

pytestmark = pytest.mark.asyncio


def response(message: dict[str, object], finish: str = "stop") -> dict[str, object]:
    return {
        "id": "test",
        "object": "chat.completion",
        "created": 0,
        "model": "test",
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
    }


async def test_protocol_roundtrip() -> None:
    requests: list[dict[str, object]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json=response(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "b",
                            "type": "function",
                            "function": {"name": "calculator", "arguments": "{bad"},
                        }
                    ],
                },
                "tool_calls",
            ),
        )

    async with AsyncOpenAI(
        api_key="test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    ) as sdk:
        client = OpenAICompatibleClient(sdk, "test")
        result = await client.complete(
            [
                Message(role="user", content="question"),
                Message(
                    role="assistant",
                    tool_calls=(ToolCall(call_id="a", name="datetime", arguments_json="{}"),),
                ),
                Message(role="tool", content="2026", tool_call_id="a"),
            ],
            [ToolDefinition(name="datetime", description="UTC", parameters={"type": "object"})],
        )
    assert result.tool_calls[0].arguments_json == "{bad"
    assert requests[0]["messages"] == [
        {"role": "user", "content": "question"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "a", "type": "function", "function": {"name": "datetime", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "content": "2026", "tool_call_id": "a"},
    ]
    assert requests[0]["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "datetime",
                "description": "UTC",
                "parameters": {"type": "object"},
            },
        }
    ]


@pytest.mark.parametrize(
    "payload",
    [
        response({"role": "assistant", "content": ""}),
        response({"role": "assistant", "content": "partial"}, "length"),
        response({"role": "assistant", "content": "filtered"}, "content_filter"),
        response({"role": "assistant", "content": "text"}, "tool_calls"),
        {"choices": []},
        response({"role": "user", "content": "wrong"}),
    ],
)
async def test_protocol_errors(payload: dict[str, object]) -> None:
    async with AsyncOpenAI(
        api_key="test",
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
        ),
    ) as sdk:
        with pytest.raises(LLMProtocolError):
            await OpenAICompatibleClient(sdk, "test").complete([], [])


@pytest.mark.parametrize("failure", ["server", "timeout"])
async def test_failure_without_retry(failure: str) -> None:
    attempts = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if failure == "timeout":
            raise httpx.ReadTimeout("sensitive details", request=request)
        return httpx.Response(500, json={"error": {"message": "sensitive details"}})

    async with AsyncOpenAI(
        api_key="test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    ) as sdk:
        with pytest.raises(LLMError, match="Model request failed") as error:
            await OpenAICompatibleClient(sdk, "test").complete([], [])
        assert "sensitive" not in str(error.value)
    assert attempts == 1


async def test_final_answer_without_tools() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert "tools" not in json.loads(request.content)
        return httpx.Response(200, json=response({"role": "assistant", "content": "done"}))

    async with AsyncOpenAI(
        api_key="test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    ) as sdk:
        assert (await OpenAICompatibleClient(sdk, "test").complete([], [])).content == "done"


@pytest.mark.parametrize(
    "calls",
    [
        [{"id": "a", "type": "function", "function": {"name": "datetime", "arguments": "{}"}}] * 2,
        [{"type": "function", "function": {"name": "datetime", "arguments": "{}"}}],
        [{"id": "a", "type": "function", "function": {"name": "datetime", "arguments": {}}}],
        [{"id": "a", "type": "custom", "custom": {"name": "custom", "input": "x"}}],
    ],
)
async def test_malformed_calls(calls: list[dict[str, object]]) -> None:
    payload = response({"role": "assistant", "content": None, "tool_calls": calls}, "tool_calls")
    async with AsyncOpenAI(
        api_key="test",
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
        ),
    ) as sdk:
        with pytest.raises(LLMProtocolError):
            await OpenAICompatibleClient(sdk, "test").complete([], [])
