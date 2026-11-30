from collections.abc import Sequence

from agent_runtime.llm.models import Message
from agent_runtime.tools.schemas import ToolDefinition


class FakeLLM:
    def __init__(self, replies: Sequence[Message | Exception]) -> None:
        self.replies = list(replies)
        self.requests: list[tuple[Message, ...]] = []

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        self.requests.append(tuple(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
