"""Tool admission, bounded retries and in-process duplicate protection."""

import asyncio
import copy
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Protocol

from pydantic import ValidationError

from agent_runtime.llm.models import ToolCall
from agent_runtime.observability.tracer import emit, observed
from agent_runtime.tools.errors import TransientToolError
from agent_runtime.tools.permissions import is_allowed
from agent_runtime.tools.records import ExecutionStore, RecordCapacityError, RecordConflict
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ExecutionContext, RegisteredTool, ToolResult


def _reject_constant(value: str) -> None:
    raise ValueError("Nonstandard JSON numeric constant")


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


class ExecutionJournal(Protocol):
    def reject(self, call: ToolCall, result: ToolResult) -> ToolResult: ...

    async def execute(
        self,
        call: ToolCall,
        tool: RegisteredTool,
        context: ExecutionContext,
        run: Callable[[], Awaitable[ToolResult]],
    ) -> ToolResult: ...


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, *, max_records: int = 1024) -> None:
        self._registry = registry
        self._store = ExecutionStore(max_records)

    @observed("tool")
    async def execute(
        self,
        call: ToolCall,
        *,
        context: ExecutionContext | None = None,
        journal: ExecutionJournal | None = None,
    ) -> ToolResult:
        started = time.monotonic()
        context = context or ExecutionContext(scope="default")

        def failure(code: str, message: str) -> ToolResult:
            result = ToolResult(
                call.call_id, False, message, code, elapsed_seconds=time.monotonic() - started
            )
            return journal.reject(call, result) if journal is not None else result

        try:
            tool = self._registry.get(call.name)
        except KeyError:
            return failure("unknown_tool", "Tool is not registered")
        # Authorization must also precede cached result lookup.
        if not is_allowed(tool, context):
            return failure("permission_denied", "Tool permission denied")
        try:
            arguments = json.loads(
                call.arguments_json, parse_constant=_reject_constant, object_pairs_hook=_object
            )
            if not isinstance(arguments, dict):
                raise ValueError("Arguments must be an object")
            # Also rejects overflow to infinity (e.g. 1e999), including nested values.
            canonical = json.dumps(
                arguments, sort_keys=True, allow_nan=False, separators=(",", ":")
            )
        except (ValueError, RecursionError):
            return failure("invalid_json", "Arguments must be a finite JSON object")
        if tool.arguments_model is not None:
            try:
                validated = tool.arguments_model.model_validate(arguments, strict=True)
                arguments = validated.model_dump(mode="python")
            except ValidationError:
                return failure("invalid_arguments", "Arguments do not match the tool schema")
            except Exception:
                return failure("tool_error", "Tool argument validator failed")

        if journal is not None:
            return await journal.execute(
                call, tool, context, lambda: self._run(call, tool, arguments, started)
            )
        if context.idempotency_key is None:
            return await self._run(call, tool, arguments, started)
        # Use original JSON: reordered object keys match; distinct values remain distinct.
        fingerprint = hashlib.sha256(
            json.dumps([call.name, tool.generation, canonical]).encode("utf-8")
        ).hexdigest()
        try:
            record, owner = self._store.reserve(context.scope, context.idempotency_key, fingerprint)
        except RecordConflict:
            return failure("idempotency_conflict", "Idempotency key has a different request")
        except RecordCapacityError:
            return failure("record_capacity", "Execution record capacity reached")
        if not owner:
            # Cancelling a waiter cannot cancel the owner's shared result.
            result = await asyncio.shield(record.completion)
            return replace(
                result,
                call_id=call.call_id,
                cached=True,
                elapsed_seconds=time.monotonic() - started,
            )
        try:
            result = await self._run(call, tool, arguments, started)
        except BaseException:
            # Preserve an uncertain outcome: cancellation is not proof of no side effect.
            record.completion.set_result(
                replace(failure("execution_interrupted", "Execution interrupted"), attempts=None)
            )
            raise
        record.completion.set_result(result)
        return result

    async def _run(
        self, call: ToolCall, tool: RegisteredTool, arguments: dict[str, object], started: float
    ) -> ToolResult:
        policy = tool.policy
        for attempt in range(1, policy.max_attempts + 1):
            emit("tool.attempt", attempt=attempt, call_id=call.call_id)
            retryable = False
            try:
                async with asyncio.timeout(policy.timeout_seconds) as deadline:
                    content = await tool.handler(copy.deepcopy(arguments))
                # A cooperative handler might catch cancellation and return late.
                if deadline.expired():
                    raise TimeoutError
                if not isinstance(content, str) or not content.strip():
                    return ToolResult(
                        call.call_id,
                        False,
                        "Tool returned an invalid result",
                        "invalid_result",
                        attempt,
                        time.monotonic() - started,
                    )
                return ToolResult(
                    call.call_id,
                    True,
                    content,
                    attempts=attempt,
                    elapsed_seconds=time.monotonic() - started,
                )
            except TimeoutError:
                code, message, retryable = "timeout", "Tool execution timed out", True
            except TransientToolError:
                code, message, retryable = "transient_error", "Temporary tool failure", True
            except ValidationError:
                code, message = "invalid_arguments", "Arguments do not match the tool schema"
            except Exception:
                code, message = "tool_error", "Tool execution failed"
            if not (retryable and policy.retry_safe and attempt < policy.max_attempts):
                return ToolResult(
                    call.call_id, False, message, code, attempt, time.monotonic() - started
                )
            await asyncio.sleep(min(60.0, policy.backoff_seconds * 2 ** (attempt - 1)))
        raise AssertionError("Validated policy always permits at least one attempt")
