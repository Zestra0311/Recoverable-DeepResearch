"""Conservative byte-based estimate with an explicit provider framing margin."""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from agent_runtime.llm.models import Message
from agent_runtime.tools.schemas import ToolDefinition


class ContextBudgetError(ValueError):
    """Required context cannot fit the configured input budget."""


@dataclass(frozen=True)
class TokenBudget:
    window: int = 16384
    output_reserve: int = 2048
    framing_margin: int = 512

    def __post_init__(self) -> None:
        if any(
            type(x) is not int
            for x in (
                self.window,
                self.output_reserve,
                self.framing_margin,
            )
        ):
            raise ValueError("Budget values must be integers")
        if min(self.output_reserve, self.framing_margin) < 0 or self.input_limit <= 0:
            raise ValueError("Budget must leave positive input space")

    @property
    def input_limit(self) -> int:
        return self.window - self.output_reserve - self.framing_margin

    def estimate(self, messages: Sequence[Message], tools: Sequence[ToolDefinition]) -> int:
        payload = {
            "messages": [m.model_dump(mode="json") for m in messages],
            "tools": [t.model_dump(mode="json") for t in tools],
        }
        return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
