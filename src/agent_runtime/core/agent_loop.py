"""A bounded request -> tool -> result -> request loop."""

import json
from collections.abc import Callable, Mapping, Sequence
from uuid import uuid4

from agent_runtime.context.manager import ContextManager
from agent_runtime.core.exceptions import LLMError, LLMProtocolError
from agent_runtime.core.state import LoopCheckpoint, RunResult, RunState
from agent_runtime.llm.client import LLMClient, traced_complete
from agent_runtime.llm.models import Message
from agent_runtime.observability.tracer import observed
from agent_runtime.tools.executor import ExecutionJournal, ToolExecutor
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

    @observed("run")
    async def run(
        self,
        user_input: str,
        *,
        context: ExecutionContext | None = None,
        idempotency_keys: Mapping[str, str] | None = None,
        history: Sequence[Message] = (),
        context_manager: ContextManager | None = None,
        on_message: Callable[[Message], None] | None = None,
        checkpoint: LoopCheckpoint | None = None,
        on_checkpoint: Callable[[LoopCheckpoint], None] | None = None,
        journal: ExecutionJournal | None = None,
    ) -> RunResult:
        context = context or ExecutionContext(scope=uuid4().hex)
        if context.idempotency_key is not None:
            raise ValueError("Supply per-call idempotency_keys to AgentLoop.run")
        keys = dict(idempotency_keys or {})
        if any(not isinstance(key, str) or not key for key in (*keys, *keys.values())):
            raise ValueError("Idempotency call IDs and keys must be nonempty strings")
        if checkpoint is not None and checkpoint.max_steps != self._max_steps:
            raise ValueError("Resume requires the original max_steps budget")
        user_message = Message(role="user", content=user_input)
        state = RunState(
            messages=list(checkpoint.messages)
            if checkpoint
            else [self._system, *history, user_message],
            model_calls=checkpoint.model_calls if checkpoint else 0,
        )
        pending = list(checkpoint.pending) if checkpoint else []

        def save() -> None:
            if on_checkpoint is not None:
                on_checkpoint(
                    LoopCheckpoint(
                        messages=tuple(state.messages),
                        model_calls=state.model_calls,
                        max_steps=self._max_steps,
                        pending=tuple(pending),
                    )
                )

        if checkpoint is None:
            if on_message is not None:
                on_message(user_message)
            save()
        turn_start = max(i for i, message in enumerate(state.messages) if message.role == "user")
        seen_ids = {call.call_id for m in state.messages[turn_start:] for call in m.tool_calls}
        while True:
            while pending:
                call = pending[0]
                call_context = ExecutionContext(
                    scope=context.scope,
                    permissions=context.permissions,
                    idempotency_key=keys.get(call.call_id),
                )
                result = await self._executor.execute(call, context=call_context, journal=journal)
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
                pending.pop(0)
                save()
                if on_message is not None:
                    on_message(state.messages[-1])
            last = state.messages[-1]
            if last.role == "assistant" and not last.tool_calls:
                return RunResult(
                    "completed", last.content, tuple(state.messages), state.model_calls
                )
            if state.model_calls >= self._max_steps:
                return RunResult("max_steps", None, tuple(state.messages), state.model_calls)
            # Count attempts, including failed requests. No hidden retry budget.
            state.model_calls += 1
            save()
            try:
                definitions = self._registry.definitions(context)
                messages = (
                    context_manager.assemble(state.messages, definitions)
                    if context_manager is not None
                    else tuple(state.messages)
                )
                reply = await traced_complete(self._client, messages, definitions)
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
            pending = list(reply.tool_calls)
            seen_ids.update(ids)
            save()
            if on_message is not None:
                on_message(reply)
