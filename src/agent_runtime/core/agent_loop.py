"""A bounded request -> tool -> result -> request loop."""

import json
from collections.abc import Mapping
from uuid import uuid4

from agent_runtime.core.exceptions import LLMError, LLMProtocolError
from agent_runtime.core.state import RunResult, RunState
from agent_runtime.llm.client import LLMClient
from agent_runtime.llm.models import Message
from agent_runtime.tools.executor import ToolExecutor
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ExecutionContext


class AgentLoop:
    def __init__(
        self,
        client: LLMClient,
        registry: ToolRegistry,
        *,
        max_steps: int = 8,
        system_prompt: str = "Use tools when needed. Answer using their results.",
    ) -> None:
        if type(max_steps) is not int or max_steps <= 0:
            raise ValueError("max_steps must be a positive integer")
        self._system = Message(role="system", content=system_prompt)
        self._client = client
        self._registry = registry
        self._executor = ToolExecutor(registry)
        self._max_steps = max_steps

    async def run(
        self,
        user_input: str,
        *,
        context: ExecutionContext | None = None,
        idempotency_keys: Mapping[str, str] | None = None,
    ) -> RunResult:
        context = context or ExecutionContext(scope=uuid4().hex)
        if context.idempotency_key is not None:
            raise ValueError("Supply per-call idempotency_keys to AgentLoop.run")
        keys = dict(idempotency_keys or {})
        if any(not isinstance(key, str) or not key for key in (*keys, *keys.values())):
            raise ValueError("Idempotency call IDs and keys must be nonempty strings")
        state = RunState(messages=[self._system, Message(role="user", content=user_input)])
        seen_ids: set[str] = set()
        for _ in range(self._max_steps):
            # Count attempts, including failed requests. No hidden retry budget.
            state.model_calls += 1
            try:
                reply = await self._client.complete(
                    tuple(state.messages), self._registry.definitions(context)
                )
                if reply.role != "assistant":
                    raise LLMProtocolError("Expected assistant response")
                ids = {call.call_id for call in reply.tool_calls}
                if ids & seen_ids:
                    raise LLMProtocolError("Repeated tool call ID within one run")
            except LLMProtocolError:
                return RunResult(
                    "failed", None, tuple(state.messages), state.model_calls, "llm_protocol_error"
                )
            except LLMError:
                return RunResult(
                    "failed", None, tuple(state.messages), state.model_calls, "llm_error"
                )
            state.messages.append(reply)
            if not reply.tool_calls:
                return RunResult(
                    "completed", reply.content, tuple(state.messages), state.model_calls
                )
            seen_ids.update(ids)
            for call in reply.tool_calls:
                call_context = ExecutionContext(
                    scope=context.scope,
                    permissions=context.permissions,
                    idempotency_key=keys.get(call.call_id),
                )
                result = await self._executor.execute(call, context=call_context)
                # A JSON envelope distinguishes an error from successful tool content.
                state.messages.append(
                    Message(
                        role="tool",
                        tool_call_id=result.call_id,
                        content=json.dumps(
                            {
                                "ok": result.ok,
                                "content": result.content,
                                "error_code": result.error_code,
                                "attempts": result.attempts,
                                "elapsed_seconds": result.elapsed_seconds,
                                "cached": result.cached,
                            },
                            ensure_ascii=False,
                        ),
                    )
                )
        return RunResult("max_steps", None, tuple(state.messages), state.model_calls)
