"""Non-streaming OpenAI-compatible adapter with a replaceable LLM contract."""

import math
from collections.abc import Sequence
from typing import Protocol, cast

from openai import APIError, AsyncOpenAI, omit
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam
from pydantic import ValidationError

from agent_runtime.core.exceptions import LLMError, LLMProtocolError
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.observability.tracer import content, emit, span
from agent_runtime.tools.schemas import ToolDefinition


class LLMClient(Protocol):
    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message: ...


def _message_payload(message: Message) -> ChatCompletionMessageParam:
    payload: dict[str, object] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.call_id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments_json},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id is not None:
        payload["tool_call_id"] = message.tool_call_id
    # Message validators enforce the role-specific TypedDict union.
    return cast(ChatCompletionMessageParam, payload)


class OpenAICompatibleClient:
    """Borrows an SDK client; its creator owns and closes the connection pool."""

    def __init__(self, client: AsyncOpenAI, model: str, *, timeout: float = 30.0) -> None:
        if not model.strip():
            raise ValueError("model must be nonempty")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self._client = client.with_options(max_retries=0, timeout=timeout)
        self._model = model

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        definitions = [
            cast(ChatCompletionToolParam, {"type": "function", "function": tool.model_dump()})
            for tool in tools
        ]
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[_message_payload(message) for message in messages],
                tools=definitions if definitions else omit,
            )
        except APIError:
            raise LLMError("Model request failed") from None
        if response.usage is not None:
            emit(
                "llm.usage",
                model=self._model,
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
            )
        try:
            if len(response.choices) != 1:
                raise LLMProtocolError("Expected one model choice")
            choice = response.choices[0]
            raw = choice.message
            if raw.role != "assistant":
                raise LLMProtocolError("Expected an assistant response")
            calls: list[ToolCall] = []
            for call in raw.tool_calls or []:
                if call.type != "function":
                    raise LLMProtocolError("Unsupported tool call type")
                calls.append(
                    ToolCall(
                        call_id=call.id,
                        name=call.function.name,
                        arguments_json=call.function.arguments,
                    )
                )
            expected_finish = "tool_calls" if calls else "stop"
            if choice.finish_reason != expected_finish:
                raise LLMProtocolError("Incomplete or inconsistent model response")
            return Message(role="assistant", content=raw.content, tool_calls=tuple(calls))
        except (ValidationError, AttributeError, TypeError):
            raise LLMProtocolError("Malformed model response") from None


async def traced_complete(
    client: LLMClient, messages: Sequence[Message], tools: Sequence[ToolDefinition]
) -> Message:
    with span("llm"):
        emit(
            "llm.request",
            message_count=len(messages),
            tool_count=len(tools),
            content=content(messages),
        )
        reply = await client.complete(messages, tools)
        emit("llm.response", tool_calls=len(reply.tool_calls), content=content(reply))
        return reply
