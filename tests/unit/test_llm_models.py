import pytest
from pydantic import ValidationError

from agent_runtime.llm.models import Message, ToolCall


def test_tool_request_and_result() -> None:
    call = ToolCall(call_id="a", name="calculator", arguments_json="{bad json")
    request = Message(role="assistant", tool_calls=(call,))
    result = Message(role="tool", content='{"ok":true}', tool_call_id=call.call_id)
    assert request.content is None
    assert result.tool_call_id == request.tool_calls[0].call_id


@pytest.mark.parametrize(
    "payload",
    [
        {"role": "user", "content": "hello", "tool_call_id": "a"},
        {"role": "tool", "content": "result"},
        {"role": "tool", "content": "result", "tool_call_id": " "},
        {"role": "assistant", "content": " "},
        {"role": "system", "content": None},
        {"role": "unknown", "content": "x"},
    ],
)
def test_invalid_messages(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Message.model_validate(payload)


def test_call_ownership_and_duplicates() -> None:
    call = ToolCall(call_id="a", name="datetime", arguments_json="{}")
    with pytest.raises(ValidationError):
        Message(role="user", content="hello", tool_calls=(call,))
    with pytest.raises(ValidationError):
        Message(role="assistant", tool_calls=(call, call))


@pytest.mark.parametrize("field", ["call_id", "name"])
def test_blank_identifiers(field: str) -> None:
    payload = {"call_id": "a", "name": "datetime", "arguments_json": "{}"}
    payload[field] = " "
    with pytest.raises(ValidationError):
        ToolCall.model_validate(payload)
