"""Serial DAG execution using the existing AgentLoop and context budget."""

import asyncio
import json

from agent_runtime.context.manager import ContextManager
from agent_runtime.context.token_budget import TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.core.state import LoopCheckpoint
from agent_runtime.memory.manager import MemoryManager
from agent_runtime.observability.tracer import emit, span
from agent_runtime.planning.task import Checkpoint, Plan, Status, TaskProgress
from agent_runtime.recovery.checkpoint import CheckpointStore
from agent_runtime.recovery.journal import DurableJournal, RecoveryRequired
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.schemas import ExecutionContext


class TaskScheduler:
    def __init__(
        self,
        store: CheckpointStore,
        repository: SessionRepository,
        loop: AgentLoop,
        *,
        budget: TokenBudget | None = None,
        memory: MemoryManager | None = None,
    ) -> None:
        self.store, self.repository, self.loop = store, repository, loop
        self.budget = budget or TokenBudget()
        self.memory = memory

    def create(self, plan: Plan, session_id: str, user_id: str) -> Checkpoint:
        session = self.repository.get(session_id, user_id)
        checkpoint = Checkpoint(
            session_id=session_id,
            user_id=user_id,
            plan=plan,
            tasks={t.task_id: TaskProgress() for t in plan.tasks},
            history=self.repository.history(session_id, user_id),
            constraints=session.constraints,
            session_objective=session.objective,
            memories=self.memory.retriever.retrieve(user_id, plan.objective) if self.memory else (),
        )
        self.store.create(checkpoint)
        return checkpoint

    async def run(
        self,
        plan_id: str,
        user_id: str,
        *,
        permissions: frozenset[str] = frozenset(),
        interrupt_after: str | None = None,
        retry_failed: bool = False,
        abandoned_owner: str | None = None,
    ) -> Checkpoint:
        initial = self.store.load(plan_id, user_id)
        with span("plan", session_id=initial.session_id, plan_id=plan_id):
            if initial.status in {Status.INTERRUPTED, Status.RUNNING, Status.FAILED}:
                emit("recovery.attempt", plan_id=plan_id, previous_status=initial.status.value)
            self.repository.get(initial.session_id, user_id)
            if interrupt_after is not None and interrupt_after not in initial.tasks:
                raise ValueError("Unknown interrupt node")
            checkpoint = self.store.claim(plan_id, user_id, abandoned_owner=abandoned_owner)
            owner = checkpoint.owner

            def save() -> None:
                self.store.save(checkpoint, owner=owner)
                emit("checkpoint.saved", plan_id=plan_id, version=checkpoint.version)

            current: TaskProgress | None = None
            try:
                if checkpoint.status in {Status.COMPLETED, Status.CANCELLED}:
                    return checkpoint
                if checkpoint.status == Status.FAILED and not retry_failed:
                    return checkpoint
                checkpoint.status = Status.RUNNING
                save()
                for _ in checkpoint.plan.tasks:
                    done = {
                        key
                        for key, value in checkpoint.tasks.items()
                        if value.status == Status.COMPLETED
                    }
                    ready = next(
                        (
                            t
                            for t in checkpoint.plan.tasks
                            if t.task_id not in done and set(t.dependencies) <= done
                        ),
                        None,
                    )
                    if ready is None:
                        break
                    current = checkpoint.tasks[ready.task_id]
                    if current.status in {Status.PENDING, Status.FAILED} and current.attempts >= 3:
                        current.status = checkpoint.status = Status.FAILED
                        current.error = "task_attempt_budget"
                        save()
                        return checkpoint
                    if current.status in {Status.PENDING, Status.FAILED}:
                        current.attempts += 1
                    current.status = Status.RUNNING
                    current.error = None
                    save()

                    def snapshot(
                        value: LoopCheckpoint,
                        progress: TaskProgress | None = current,
                    ) -> None:
                        assert progress is not None
                        progress.loop = value
                        save()

                    prompt = json.dumps(
                        {
                            "task": ready.instruction,
                            "dependency_results": {
                                key: checkpoint.tasks[key].output for key in ready.dependencies
                            },
                        },
                        ensure_ascii=False,
                    )
                    with span("task", task_id=ready.task_id):
                        result = await self.loop.run(
                            prompt,
                            history=checkpoint.history,
                            context=ExecutionContext(scope=plan_id, permissions=permissions),
                            context_manager=ContextManager(
                                self.budget,
                                json.dumps(
                                    {
                                        "session_objective": checkpoint.session_objective,
                                        "plan_objective": checkpoint.plan.objective,
                                    },
                                    ensure_ascii=False,
                                ),
                                checkpoint.constraints,
                                memories=checkpoint.memories,
                            ),
                            checkpoint=current.loop,
                            on_checkpoint=snapshot,
                            journal=DurableJournal(current, save),
                        )
                        if result.status != "completed":
                            current.status = checkpoint.status = Status.FAILED
                            current.error = result.error_code or result.status
                            save()
                            return checkpoint
                        current.status, current.output = Status.COMPLETED, result.final_answer
                        all_done = all(
                            t.status == Status.COMPLETED for t in checkpoint.tasks.values()
                        )
                        checkpoint.status = Status.COMPLETED if all_done else Status.RUNNING
                        save()
                        if interrupt_after == ready.task_id and not all_done:
                            checkpoint.status = Status.INTERRUPTED
                            save()
                            return checkpoint
                return checkpoint
            except asyncio.CancelledError:
                if current is not None and current.status == Status.RUNNING:
                    current.status = Status.INTERRUPTED
                checkpoint.status = Status.INTERRUPTED
                save()
                raise
            except RecoveryRequired as exc:
                if current is not None:
                    current.status, current.error = Status.INTERRUPTED, str(exc)
                checkpoint.status = Status.INTERRUPTED
                save()
                return checkpoint
            except Exception:
                if current is not None and current.status == Status.RUNNING:
                    current.status, current.error = Status.FAILED, "runtime_error"
                checkpoint.status = Status.FAILED
                save()
                raise
            finally:
                checkpoint.owner = None
                self.store.save(checkpoint, owner=owner)
                emit("plan.result", plan_id=plan_id, status=checkpoint.status.value)
                if initial.status in {Status.INTERRUPTED, Status.RUNNING, Status.FAILED}:
                    emit("recovery.result", ok=checkpoint.status == Status.COMPLETED)
