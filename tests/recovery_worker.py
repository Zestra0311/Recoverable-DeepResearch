"""Subprocess crash fixture: deliberately exit after a visible side effect."""

import asyncio
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.planning.scheduler import TaskScheduler
from agent_runtime.planning.task import Checkpoint, Plan, Task
from agent_runtime.recovery.checkpoint import CheckpointStore
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ExecutionPolicy, RegisteredTool, ToolDefinition


class WorkerLLM:
    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        if any(m.role == "tool" for m in messages):
            return Message(role="assistant", content="finished")
        return Message(
            role="assistant",
            tool_calls=(
                ToolCall(call_id="first", name="effect", arguments_json='{"step":1}'),
                ToolCall(call_id="second", name="effect", arguments_json='{"step":2}'),
            ),
        )


async def main() -> None:
    root, mode, safe = Path(sys.argv[1]), sys.argv[2], sys.argv[3] == "safe"

    async def effect(args: dict[str, object]) -> str:
        with (root / "effects.txt").open("a") as output:
            output.write(str(args["step"]) + "\n")
        if mode == "crash" and args["step"] == 2:
            os._exit(23)
        return "confirmed"

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            ToolDefinition(name="effect", description="fixture", parameters={}),
            effect,
            policy=ExecutionPolicy(retry_safe=safe),
        )
    )
    repository = SessionRepository(root / "session.sqlite")

    class CrashAfterResult(CheckpointStore):
        def save(self, checkpoint: Checkpoint, *, owner: str | None) -> None:
            progress = checkpoint.tasks["work"]
            if (
                mode == "result_crash"
                and progress.loop is not None
                and progress.loop.messages[-1].role == "tool"
            ):
                os._exit(24)
            super().save(checkpoint, owner=owner)

    store = CrashAfterResult(root / "checkpoint.sqlite")
    scheduler = TaskScheduler(store, repository, AgentLoop(WorkerLLM(), registry))
    try:
        if mode in {"crash", "result_crash"}:
            session = repository.create("user")
            checkpoint = scheduler.create(
                Plan(
                    objective="test", tasks=(Task(task_id="work", instruction="perform two steps"),)
                ),
                session.session_id,
                "user",
            )
            (root / "plan.txt").write_text(checkpoint.plan_id)
        else:
            checkpoint = store.load((root / "plan.txt").read_text(), "user")
        result = await scheduler.run(
            checkpoint.plan_id,
            "user",
            abandoned_owner=checkpoint.owner,
        )
        print(result.status.value)
    finally:
        store.close()
        repository.close()


if __name__ == "__main__":
    asyncio.run(main())
