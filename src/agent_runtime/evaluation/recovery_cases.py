"""Recovery evaluation using real durable plans, including a fresh interpreter."""

import asyncio
import json
import sys
from pathlib import Path

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.evaluation.cases import ScriptedClient, require
from agent_runtime.llm.models import Message
from agent_runtime.observability.models import TraceEvent
from agent_runtime.observability.tracer import accept_worker_event, current_context, span
from agent_runtime.planning.scheduler import TaskScheduler
from agent_runtime.planning.task import Plan, Status, Task
from agent_runtime.recovery.checkpoint import CheckpointStore
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.registry import ToolRegistry


async def recovery_case(variant: int, directory: Path) -> None:
    count = variant + 2
    store = CheckpointStore(directory / "checkpoint.sqlite")
    repo = SessionRepository(directory / "session.sqlite")
    plan = Plan(
        objective="recover ordered tasks",
        tasks=tuple(
            Task(
                task_id=f"task{i}",
                instruction=f"answer {i}",
                dependencies=(f"task{i - 1}",) if i else (),
            )
            for i in range(count)
        ),
    )
    session = repo.create("user")
    first = ScriptedClient([Message(role="assistant", content="preserved")])
    scheduler = TaskScheduler(store, repo, AgentLoop(first, ToolRegistry()))
    checkpoint = scheduler.create(plan, session.session_id, "user")
    try:
        checkpoint = await scheduler.run(checkpoint.plan_id, "user", interrupt_after="task0")
        require(checkpoint.status == Status.INTERRUPTED, "did not interrupt")
    finally:
        store.close()
        repo.close()
    with span("recovery", session_id=session.session_id):
        if variant == 5:
            context = current_context()
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "agent_runtime.evaluation.recovery_worker",
                str(directory),
                checkpoint.plan_id,
                str(count),
                context.trace_id if context else "offline",
                context.span_id if context else "offline",
                session.session_id,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=20)
            except BaseException:
                if process.returncode is None:
                    process.kill()
                await process.communicate()
                raise
            require(process.returncode == 0, "worker failed: " + stderr.decode()[:500])
            require(json.loads(stdout)["requests"] == count - 1, "worker repeated completed task")
            for line in (directory / "worker.jsonl").read_text(encoding="utf-8").splitlines():
                event = TraceEvent.model_validate_json(line)
                # Worker trace wall time is nested in the parent wall time, not additive.
                if event.kind.startswith("trace."):
                    event = event.model_copy(
                        update={"kind": event.kind.replace("trace.", "worker.")}
                    )
                accept_worker_event(event)
        else:
            await resume(directory, checkpoint.plan_id, count)


async def resume(directory: Path, plan_id: str, count: int) -> int:
    store = CheckpointStore(directory / "checkpoint.sqlite")
    repo = SessionRepository(directory / "session.sqlite")
    client = ScriptedClient(
        [Message(role="assistant", content=f"resumed-{i}") for i in range(count - 1)]
    )
    try:
        scheduler = TaskScheduler(store, repo, AgentLoop(client, ToolRegistry()))
        checkpoint = await scheduler.run(plan_id, "user")
        require(checkpoint.status == Status.COMPLETED, "resume did not complete")
        require(checkpoint.tasks["task0"].output == "preserved", "completed output overwritten")
        require(len(client.requests) == count - 1, "completed task executed again")
        await scheduler.run(plan_id, "user")
        require(len(client.requests) == count - 1, "completed plan replayed")
        return len(client.requests)
    finally:
        store.close()
        repo.close()
