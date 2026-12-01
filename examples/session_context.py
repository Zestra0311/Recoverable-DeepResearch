"""Offline multi-turn demo, bounded context and reopening a SQLite history."""

import asyncio
import tempfile
from collections.abc import Sequence
from pathlib import Path

from agent_runtime.context.token_budget import TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.models import Message
from agent_runtime.session.manager import SessionManager
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolDefinition


class DemoClient:
    """Scripted responses demonstrate plumbing, not model reasoning."""

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        size = TokenBudget().estimate(messages, tools)
        print(f"model input estimate: {size} bytes; summary: {'Lossy history' in str(messages)}")
        return Message(role="assistant", content="Scripted acknowledgement of this turn.")


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "demo.sqlite"
        repo = SessionRepository(path)
        session = repo.create("demo", objective="Compare runtimes", constraints=("Keep citations",))
        try:
            manager = SessionManager(
                repo, AgentLoop(DemoClient(), ToolRegistry()), budget=TokenBudget(2400, 200, 100)
            )
            for i in range(8):
                await manager.run(
                    session.session_id, "demo", f"Turn {i}: " + "research notes " * 20
                )
        finally:
            repo.close()
        reopened = SessionRepository(path)
        try:
            print(f"reopened history: {len(reopened.history(session.session_id, 'demo'))} messages")
            print(f"durable events: {len(reopened.events(session.session_id, 'demo'))}")
        finally:
            reopened.close()


if __name__ == "__main__":
    asyncio.run(main())
