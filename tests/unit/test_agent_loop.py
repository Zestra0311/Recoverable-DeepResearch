import asyncio
import json
from collections.abc import Sequence

import pytest

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.core.exceptions import LLMError, LLMProtocolError
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolDefinition
from tests.fakes import FakeLLM

pytestmark = pytest.mark.asyncio


def registry() -> ToolRegistry:
    result = ToolRegistry()
    result.register(calculator_tool())
    return result


def request(call_id: str, arguments: str = '{"operation":"add","a":1,"b":2}') -> ToolCall:
    return ToolCall(call_id=call_id, name="calculator", arguments_json=arguments)


async def test_direct_answer_and_run_isolation() -> None:
    llm = FakeLLM(
        [Message(role="assistant", content="first"), Message(role="assistant", content="second")]
    )
    loop = AgentLoop(llm, registry())
    first = await loop.run("one")
    second = await loop.run("two")
    assert (first.status, first.final_answer, first.model_calls) == ("completed", "first", 1)
    assert second.final_answer == "second"
    assert [message.content for message in llm.requests[1]] == [
        "Use tools when needed. Answer using their results.",
        "two",
    ]
    assert first.messages[1].content == "one"


async def test_multiple_calls_in_order_and_text_is_not_final() -> None:
    llm = FakeLLM(
        [
            Message(role="assistant", content="working", tool_calls=(request("a"), request("b"))),
            Message(role="assistant", content="done"),
        ]
    )
    result = await AgentLoop(llm, registry()).run("question")
    assert result.final_answer == "done"
    assert [m.tool_call_id for m in llm.requests[1] if m.role == "tool"] == ["a", "b"]
    assert [m.role for m in result.messages] == [
        "system",
        "user",
        "assistant",
        "tool",
        "tool",
        "assistant",
    ]


async def test_error_returned_then_model_can_correct() -> None:
    llm = FakeLLM(
        [
            Message(role="assistant", tool_calls=(request("bad", "{}"),)),
            Message(role="assistant", tool_calls=(request("good"),)),
            Message(role="assistant", content="3"),
        ]
    )
    result = await AgentLoop(llm, registry()).run("question")
    assert result.status == "completed"
    failure = json.loads(llm.requests[1][-1].content or "")
    assert failure["error_code"] == "invalid_arguments"
    assert json.loads(llm.requests[2][-1].content or "")["ok"] is True


@pytest.mark.parametrize("limit", [1, 2, 3])
async def test_budget_and_last_tool_result(limit: int) -> None:
    llm = FakeLLM([Message(role="assistant", tool_calls=(request(str(i)),)) for i in range(limit)])
    result = await AgentLoop(llm, registry(), max_steps=limit).run("question")
    assert result.status == "max_steps"
    assert result.final_answer is None
    assert len(llm.requests) == result.model_calls == limit
    assert result.messages[-1].role == "tool"
    assert result.messages[-1].tool_call_id == str(limit - 1)


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
async def test_invalid_budget(limit: int) -> None:
    with pytest.raises(ValueError):
        AgentLoop(FakeLLM([]), registry(), max_steps=limit)


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (LLMError("sensitive"), "llm_error"),
        (LLMProtocolError("sensitive"), "llm_protocol_error"),
        (Message(role="user", content="wrong role"), "llm_protocol_error"),
    ],
)
async def test_model_failure(failure: Message | Exception, code: str) -> None:
    result = await AgentLoop(FakeLLM([failure]), registry()).run("question")
    assert (result.status, result.error_code, result.model_calls) == ("failed", code, 1)
    assert result.final_answer is None


async def test_reused_call_id_rejected_before_execution() -> None:
    llm = FakeLLM([Message(role="assistant", tool_calls=(request("same"),))] * 2)
    result = await AgentLoop(llm, registry()).run("question")
    assert result.error_code == "llm_protocol_error"
    assert len([m for m in result.messages if m.role == "tool"]) == 1


async def test_model_cancellation_propagates() -> None:
    class CancelledLLM:
        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
        ) -> Message:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await AgentLoop(CancelledLLM(), registry()).run("question")


async def test_one_tool_failure_does_not_drop_remaining_calls() -> None:
    llm = FakeLLM(
        [
            Message(role="assistant", tool_calls=(request("bad", "{}"), request("good"))),
            Message(role="assistant", content="done"),
        ]
    )
    result = await AgentLoop(llm, registry()).run("question")
    tools = [message for message in llm.requests[1] if message.role == "tool"]
    assert [message.tool_call_id for message in tools] == ["bad", "good"]
    assert [json.loads(message.content or "")["ok"] for message in tools] == [False, True]
    assert result.status == "completed"
