"""Persist intent before side effects, result before advancing the loop."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import replace

from agent_runtime.llm.models import ToolCall
from agent_runtime.planning.task import JournalEntry, TaskProgress
from agent_runtime.tools.schemas import ExecutionContext, RegisteredTool, ToolResult


class RecoveryRequired(RuntimeError):
    pass


class DurableJournal:
    def __init__(self, task: TaskProgress, save: Callable[[], None]) -> None:
        self.task = task
        self.save = save

    def reject(self, call: ToolCall, result: ToolResult) -> ToolResult:
        if call.call_id in self.task.executions:
            raise RecoveryRequired("Recovered tool no longer admitted: " + str(result.error_code))
        return result

    async def execute(
        self,
        call: ToolCall,
        tool: RegisteredTool,
        context: ExecutionContext,
        run: Callable[[], Awaitable[ToolResult]],
    ) -> ToolResult:
        fingerprint = hashlib.sha256(
            json.dumps(
                [
                    call.name,
                    json.loads(call.arguments_json),
                    tool.revision,
                    tool.definition.model_dump(),
                    tool.policy.model_dump(),
                    sorted(tool.required_permissions),
                ],
                sort_keys=True,
                allow_nan=False,
            ).encode()
        ).hexdigest()
        entry = self.task.executions.get(call.call_id)
        if entry is not None:
            if entry.fingerprint != fingerprint:
                raise RecoveryRequired("Tool contract changed; host reconciliation required")
            if entry.result is not None:
                return replace(entry.result, cached=True)
            if not tool.policy.retry_safe:
                raise RecoveryRequired("Uncertain side effect; host reconciliation required")
            if entry.attempts >= 3:
                raise RecoveryRequired("Recovery execution budget exhausted")
        else:
            entry = JournalEntry(fingerprint=fingerprint)
            self.task.executions[call.call_id] = entry
        entry.attempts += 1
        self.save()
        result = await run()
        # Failed unsafe calls can have side effects too. Keep them unresolved.
        if not result.ok and not tool.policy.retry_safe:
            raise RecoveryRequired("Failed unsafe tool may have side effects; reconcile first")
        entry.result = result
        self.save()
        return result
