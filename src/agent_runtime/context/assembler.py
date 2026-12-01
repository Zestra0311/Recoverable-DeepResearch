"""Keep whole user turns, including every tool call/result pair."""

from collections.abc import Sequence

from agent_runtime.llm.models import Message


def split_turns(messages: Sequence[Message]) -> list[list[Message]]:
    turns: list[list[Message]] = []
    pending: set[str] = set()
    for message in messages:
        if message.role == "system":
            raise ValueError("History must not contain system messages")
        if message.role == "user":
            if pending:
                raise ValueError("Incomplete tool exchange")
            turns.append([])
        if not turns:
            raise ValueError("History must start with a user message")
        if message.role == "tool":
            if message.tool_call_id not in pending:
                raise ValueError("Orphan tool result")
            pending.remove(message.tool_call_id)
        elif pending:
            raise ValueError("Missing tool results")
        if message.tool_calls:
            pending.update(call.call_id for call in message.tool_calls)
        turns[-1].append(message)
    if pending:
        raise ValueError("Incomplete tool exchange")
    return turns
