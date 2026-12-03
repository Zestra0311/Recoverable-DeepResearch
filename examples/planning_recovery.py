"""Offline planning / interruption / reopening demo; --live explicitly calls a model."""

import argparse
import asyncio
import os
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.client import LLMClient, OpenAICompatibleClient
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.planning.planner import TaskPlanner
from agent_runtime.planning.task import Plan, Task
from agent_runtime.recovery.checkpoint import CheckpointStore
from agent_runtime.session.manager import SessionManager
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.builtin.datetime import datetime_tool
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolDefinition


class ScriptedClient:
    def __init__(self) -> None:
        plan = Plan(
            objective="Calculate 37 times 19 and explain the result",
            tasks=(
                Task(task_id="calculate", instruction="Calculate 37 times 19 using the calculator"),
                Task(
                    task_id="report",
                    instruction="Explain the calculation",
                    dependencies=("calculate",),
                ),
            ),
        )
        self.replies = [
            Message(role="assistant", content=plan.model_dump_json()),
            Message(
                role="assistant",
                tool_calls=(
                    ToolCall(
                        call_id="multiply",
                        name="calculator",
                        arguments_json='{"operation":"multiply","a":37,"b":19}',
                    ),
                ),
            ),
            Message(role="assistant", content="37 * 19 = 703"),
            Message(
                role="assistant",
                content="The calculator returned 703; 37 * (20 - 1) = 740 - 37 = 703.",
            ),
        ]

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        return self.replies.pop(0)


async def demonstrate(client: LLMClient) -> None:
    plan = await TaskPlanner(client).plan(
        "Calculate 37 times 19 using tools, then explain the result."
    )
    registry = ToolRegistry()
    registry.register(calculator_tool())
    registry.register(datetime_tool())
    with TemporaryDirectory() as directory:
        root = Path(directory)
        repo = SessionRepository(root / "sessions.sqlite")
        store = CheckpointStore(root / "checkpoints.sqlite")
        try:
            session = repo.create("demo-user")
            scheduler = SessionManager(repo, AgentLoop(client, registry)).planning(store)
            checkpoint = scheduler.create(plan, session.session_id, "demo-user")
            # First dependency-ready task, regardless of the model's listing order.
            first = next(task.task_id for task in plan.tasks if not task.dependencies)
            paused = await scheduler.run(checkpoint.plan_id, "demo-user", interrupt_after=first)
            print("Before reopening:", paused.status.value)
        finally:
            store.close()
            repo.close()
        repo = SessionRepository(root / "sessions.sqlite")
        store = CheckpointStore(root / "checkpoints.sqlite")
        try:
            scheduler = SessionManager(repo, AgentLoop(client, registry)).planning(store)
            done = await scheduler.run(checkpoint.plan_id, "demo-user")
            print("After reopening:", done.status.value)
            for task_id, task in done.tasks.items():
                print(task_id, task.status.value, task.output or task.error)
            if done.status.value != "COMPLETED":
                raise RuntimeError("Plan did not complete")
        finally:
            store.close()
            repo.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        model = os.environ["OPENAI_MODEL"]
        async with AsyncOpenAI() as sdk:
            await demonstrate(OpenAICompatibleClient(sdk, model))
    else:
        print("OFFLINE: scripted model responses; tools and persistence execute locally.")
        await demonstrate(ScriptedClient())


if __name__ == "__main__":
    asyncio.run(main())
