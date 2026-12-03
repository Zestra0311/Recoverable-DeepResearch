"""Coordinate a single durable conversation turn and its lifecycle."""

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.planning.scheduler import TaskScheduler
    from agent_runtime.recovery.checkpoint import CheckpointStore

from agent_runtime.context.manager import ContextManager
from agent_runtime.context.token_budget import TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.core.state import RunResult
from agent_runtime.llm.models import Message
from agent_runtime.memory.manager import MemoryManager
from agent_runtime.observability.tracer import observed
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.schemas import ExecutionContext


class SessionManager:
    def __init__(
        self,
        repository: SessionRepository,
        loop: AgentLoop,
        *,
        budget: TokenBudget | None = None,
        memory: MemoryManager | None = None,
    ) -> None:
        self.memory = memory
        self.repository = repository
        self.loop = loop
        self.budget = budget or TokenBudget()

    @observed("session")
    async def run(
        self,
        session_id: str,
        user_id: str,
        user_input: str,
        *,
        permissions: frozenset[str] = frozenset(),
    ) -> RunResult:
        Message(role="user", content=user_input)  # Validate before taking durable ownership.
        session = self.repository.get(session_id, user_id)
        run_id = self.repository.start(session_id, user_id)
        status = "failed"
        try:
            history = self.repository.history(session_id, user_id)
            result = await self.loop.run(
                user_input,
                history=history,
                context=ExecutionContext(scope=session_id, permissions=permissions),
                context_manager=ContextManager(
                    self.budget,
                    session.objective,
                    session.constraints,
                    memories=(
                        self.memory.retriever.retrieve(user_id, user_input)
                        if self.memory is not None
                        else ()
                    ),
                ),
                on_message=lambda message: self.repository.record(
                    session_id,
                    user_id,
                    run_id,
                    message,
                ),
            )
            status = result.status
            return result
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            self.repository.finish(session_id, user_id, run_id, status)

    def planning(self, store: "CheckpointStore") -> "TaskScheduler":
        """Bind planning to this session service without duplicating execution events."""
        from agent_runtime.planning.scheduler import TaskScheduler

        return TaskScheduler(
            store,
            self.repository,
            self.loop,
            budget=self.budget,
            memory=self.memory,
        )
