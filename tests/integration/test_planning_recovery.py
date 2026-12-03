import asyncio
import json
import subprocess
import sys
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.engine.interfaces import DBAPICursor, ExecutionContext, _DBAPIAnyExecuteParams

from agent_runtime.context.token_budget import ContextBudgetError, TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.core.exceptions import LLMError
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.planning.planner import TaskPlanner
from agent_runtime.planning.scheduler import TaskScheduler
from agent_runtime.planning.task import Checkpoint, Plan, Status, Task
from agent_runtime.recovery.checkpoint import CheckpointConflict, CheckpointStore
from agent_runtime.recovery.recovery_manager import RecoveryManager
from agent_runtime.session.manager import SessionManager
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ExecutionPolicy, RegisteredTool, ToolDefinition, ToolResult
from tests.fakes import FakeLLM


@pytest.fixture
def stores(tmp_path: Path) -> Iterator[tuple[CheckpointStore, SessionRepository]]:
    store = CheckpointStore(tmp_path / "checkpoint.sqlite")
    repository = SessionRepository(tmp_path / "session.sqlite")
    yield store, repository
    store.close()
    repository.close()


def plan() -> Plan:
    # Deliberately not topologically ordered.
    return Plan(
        objective="research",
        tasks=(
            Task(task_id="synthesis", instruction="summarize", dependencies=("read",)),
            Task(task_id="read", instruction="read sources"),
        ),
    )


def setup(
    stores: tuple[CheckpointStore, SessionRepository],
    client: FakeLLM,
    registry: ToolRegistry | None = None,
    budget: TokenBudget | None = None,
) -> tuple[TaskScheduler, Checkpoint]:
    store, repo = stores
    session = repo.create("user", constraints=("cite evidence",))
    manager = SessionManager(repo, AgentLoop(client, registry or ToolRegistry()), budget=budget)
    scheduler = manager.planning(store)
    return scheduler, scheduler.create(plan(), session.session_id, "user")


@pytest.mark.parametrize(
    "tasks",
    [
        [],
        [{"task_id": "a", "instruction": "x"}, {"task_id": "a", "instruction": "y"}],
        [{"task_id": "a", "instruction": "x", "dependencies": ["missing"]}],
        [{"task_id": "a", "instruction": "x", "dependencies": ["a"]}],
        [
            {"task_id": "a", "instruction": "x", "dependencies": ["b"]},
            {"task_id": "b", "instruction": "y", "dependencies": ["a"]},
        ],
        [
            {"task_id": "a", "instruction": "x", "dependencies": ["b", "b"]},
            {"task_id": "b", "instruction": "y"},
        ],
    ],
)
def test_reject_invalid_graph(tasks: list[dict[str, object]]) -> None:
    with pytest.raises(ValidationError):
        Plan.model_validate({"objective": "test", "tasks": tasks})


@pytest.mark.asyncio
async def test_planner_protocol_and_goal() -> None:
    client = FakeLLM([Message(role="assistant", content=plan().model_dump_json())])
    result = await TaskPlanner(client).plan("actual goal")
    assert result.objective == "actual goal"
    assert result.tasks == plan().tasks
    with pytest.raises(ValueError):
        await TaskPlanner(client).plan(" ")
    for text in ("not json", "x" * 128001):
        with pytest.raises(ValueError):
            await TaskPlanner(FakeLLM([Message(role="assistant", content=text)])).plan("goal")


@pytest.mark.asyncio
async def test_planner_timeout_and_error() -> None:
    class Slow:
        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
        ) -> Message:
            await asyncio.sleep(10)
            return Message(role="assistant", content="unused")

    with pytest.raises(TimeoutError):
        await TaskPlanner(Slow(), timeout=0.001).plan("goal")
    with pytest.raises(LLMError):
        await TaskPlanner(FakeLLM([LLMError("failure")])).plan("goal")


@pytest.mark.asyncio
async def test_dependencies_interrupt_resume_and_terminal_noop(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    client = FakeLLM(
        [Message(role="assistant", content="evidence"), Message(role="assistant", content="report")]
    )
    scheduler, checkpoint = setup(stores, client)
    interrupted = await scheduler.run(checkpoint.plan_id, "user", interrupt_after="read")
    assert interrupted.status == Status.INTERRUPTED
    assert interrupted.tasks["read"].output == "evidence"
    assert interrupted.tasks["synthesis"].loop is None
    done = await scheduler.run(checkpoint.plan_id, "user")
    assert done.status == Status.COMPLETED
    assert "evidence" in (client.requests[1][-1].content or "")
    assert "cite evidence" in (client.requests[1][1].content or "")
    assert (await scheduler.run(checkpoint.plan_id, "user")).status == Status.COMPLETED
    assert len(client.requests) == 2
    assert stores[0].load(checkpoint.plan_id, "user").owner is None
    with pytest.raises(KeyError):
        await scheduler.run(checkpoint.plan_id, "other")
    with pytest.raises(ValueError):
        await scheduler.run(checkpoint.plan_id, "user", interrupt_after="missing")


@pytest.mark.asyncio
async def test_failure_retry_preserves_budget(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    client = FakeLLM(
        [
            LLMError("failed"),
            Message(role="assistant", content="evidence"),
            Message(role="assistant", content="report"),
        ]
    )
    scheduler, cp = setup(stores, client)
    first = await scheduler.run(cp.plan_id, "user")
    assert first.status == Status.FAILED
    assert (await scheduler.run(cp.plan_id, "user")).status == Status.FAILED
    done = await scheduler.run(cp.plan_id, "user", retry_failed=True)
    assert done.status == Status.COMPLETED
    assert done.tasks["read"].attempts == 2
    assert done.tasks["read"].loop is not None
    assert done.tasks["read"].loop.model_calls == 2


@pytest.mark.asyncio
async def test_retry_exhaustion(stores: tuple[CheckpointStore, SessionRepository]) -> None:
    client = FakeLLM([LLMError("failed")] * 3)
    scheduler, cp = setup(stores, client)
    for _ in range(4):
        result = await scheduler.run(cp.plan_id, "user", retry_failed=True)
        assert result.status == Status.FAILED
    assert result.tasks["read"].error == "task_attempt_budget"
    assert len(client.requests) == 3


def test_cas_takeover_cancel_and_isolation(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    store, _ = stores
    _, cp = setup(stores, FakeLLM([]))
    first = store.claim(cp.plan_id, "user")
    with pytest.raises(CheckpointConflict):
        store.claim(cp.plan_id, "user")
    with pytest.raises(CheckpointConflict):
        store.claim(cp.plan_id, "user", abandoned_owner="wrong")
    second = store.claim(cp.plan_id, "user", abandoned_owner=first.owner)
    with pytest.raises(CheckpointConflict):
        store.save(first, owner=first.owner)
    owner, second.owner = second.owner, None
    store.save(second, owner=owner)
    with pytest.raises(CheckpointConflict):
        RecoveryManager(store).cancel(cp.plan_id, "user", expected_version=0)
    result = RecoveryManager(store).cancel(cp.plan_id, "user", expected_version=second.version)
    assert result.status == Status.CANCELLED
    assert all(t.status == Status.CANCELLED for t in result.tasks.values())
    with pytest.raises(KeyError):
        store.load(cp.plan_id, "other")


def test_concurrent_claim_one_winner(
    stores: tuple[CheckpointStore, SessionRepository], tmp_path: Path
) -> None:
    _, cp = setup(stores, FakeLLM([]))

    def claim() -> bool:
        store = CheckpointStore(tmp_path / "checkpoint.sqlite")
        try:
            store.claim(cp.plan_id, "user")
            return True
        except CheckpointConflict:
            return False
        finally:
            store.close()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: claim(), range(2))) == [False, True]


@pytest.mark.asyncio
async def test_budget_failure_releases_owner(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    scheduler, cp = setup(
        stores, FakeLLM([]), budget=TokenBudget(window=1024, output_reserve=512, framing_margin=256)
    )
    with pytest.raises(ContextBudgetError):
        await scheduler.run(cp.plan_id, "user")
    saved = stores[0].load(cp.plan_id, "user")
    assert saved.owner is None and saved.status == Status.FAILED


@pytest.mark.parametrize("safe", [False, True])
def test_real_process_crash_and_recovery(tmp_path: Path, safe: bool) -> None:
    worker = [sys.executable, "-m", "tests.recovery_worker", str(tmp_path)]
    option = "safe" if safe else "unsafe"
    first = subprocess.run([*worker, "crash", option], capture_output=True, text=True, timeout=30)
    assert first.returncode == 23, first.stderr
    store = CheckpointStore(tmp_path / "checkpoint.sqlite")
    try:
        plan_id = (tmp_path / "plan.txt").read_text()
        cp = store.load(plan_id, "user")
        assert cp.owner is not None
        assert cp.tasks["work"].executions["first"].result is not None
        assert cp.tasks["work"].executions["second"].result is None
        resumed = subprocess.run(
            [*worker, "resume", option], capture_output=True, text=True, timeout=30
        )
        assert resumed.returncode == 0, resumed.stderr
        lines = (tmp_path / "effects.txt").read_text().splitlines()
        if safe:
            assert "COMPLETED" in resumed.stdout
            assert lines == ["1", "2", "2"]
        else:
            assert "INTERRUPTED" in resumed.stdout
            assert lines == ["1", "2"]
            cp = store.load(plan_id, "user")
            RecoveryManager(store).resolve_tool(
                plan_id,
                "user",
                "work",
                ToolResult("second", True, "confirmed"),
                expected_version=cp.version,
            )
            final = subprocess.run(
                [*worker, "resume", option], capture_output=True, text=True, timeout=30
            )
            assert final.returncode == 0 and "COMPLETED" in final.stdout, final.stderr
            assert (tmp_path / "effects.txt").read_text().splitlines() == ["1", "2"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cancel_during_tool_and_changed_contract(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    started = asyncio.Event()
    calls = 0

    async def handler(args: dict[str, object]) -> str:
        nonlocal calls
        calls += 1
        started.set()
        await asyncio.sleep(10)
        return "done"

    registry = ToolRegistry()
    tool = RegisteredTool(ToolDefinition(name="work", description="work", parameters={}), handler)
    registry.register(tool)
    client = FakeLLM(
        [
            Message(
                role="assistant",
                tool_calls=(ToolCall(call_id="call", name="work", arguments_json="{}"),),
            )
        ]
    )
    scheduler, cp = setup(stores, client, registry)
    running = asyncio.create_task(scheduler.run(cp.plan_id, "user"))
    await started.wait()
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert stores[0].load(cp.plan_id, "user").status == Status.INTERRUPTED
    registry.unregister("work")
    registry.register(replace(tool, revision="2"))
    result = await scheduler.run(cp.plan_id, "user")
    assert result.status == Status.INTERRUPTED
    assert "contract changed" in (result.tasks["read"].error or "")
    assert calls == 1


@pytest.mark.asyncio
async def test_safe_tool_timeout_returns_to_model(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    async def slow(args: dict[str, object]) -> str:
        await asyncio.sleep(10)
        return "late"

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            ToolDefinition(name="slow", description="slow", parameters={}),
            slow,
            policy=ExecutionPolicy(timeout_seconds=0.001, retry_safe=True),
        )
    )
    client = FakeLLM(
        [
            Message(
                role="assistant",
                tool_calls=(ToolCall(call_id="call", name="slow", arguments_json="{}"),),
            ),
            Message(role="assistant", content="reported timeout"),
            Message(role="assistant", content="report"),
        ]
    )
    scheduler, cp = setup(stores, client, registry)
    result = await scheduler.run(cp.plan_id, "user")
    assert result.status == Status.COMPLETED
    assert json.loads(client.requests[1][-1].content or "")["error_code"] == "timeout"


def test_transaction_failure_rolls_back(stores: tuple[CheckpointStore, SessionRepository]) -> None:
    store, _ = stores
    _, cp = setup(stores, FakeLLM([]))

    def fail(
        conn: Connection,
        cursor: DBAPICursor,
        statement: str,
        parameters: _DBAPIAnyExecuteParams,
        context: ExecutionContext | None,
        executemany: bool,
    ) -> None:
        if statement.startswith("UPDATE"):
            raise RuntimeError("disk failure")

    event.listen(store.engine, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError):
            store.claim(cp.plan_id, "user")
    finally:
        event.remove(store.engine, "before_cursor_execute", fail)
    unchanged = store.load(cp.plan_id, "user")
    assert unchanged.version == 0 and unchanged.owner is None


def test_result_saved_before_loop_advance(tmp_path: Path) -> None:
    worker = [sys.executable, "-m", "tests.recovery_worker", str(tmp_path)]
    first = subprocess.run(
        [*worker, "result_crash", "unsafe"], capture_output=True, text=True, timeout=30
    )
    assert first.returncode == 24, first.stderr
    store = CheckpointStore(tmp_path / "checkpoint.sqlite")
    try:
        cp = store.load((tmp_path / "plan.txt").read_text(), "user")
        progress = cp.tasks["work"]
        assert progress.loop is not None and progress.loop.pending[0].call_id == "first"
        assert progress.executions["first"].result is not None
    finally:
        store.close()
    final = subprocess.run(
        [*worker, "resume", "unsafe"], capture_output=True, text=True, timeout=30
    )
    assert final.returncode == 0 and "COMPLETED" in final.stdout, final.stderr
    assert (tmp_path / "effects.txt").read_text().splitlines() == ["1", "2"]


@pytest.mark.asyncio
async def test_replay_rechecks_permission(
    stores: tuple[CheckpointStore, SessionRepository],
) -> None:
    from agent_runtime.planning.task import TaskProgress
    from agent_runtime.recovery.journal import DurableJournal, RecoveryRequired
    from agent_runtime.tools.executor import ToolExecutor
    from agent_runtime.tools.schemas import ExecutionContext as ToolContext

    calls = 0

    async def effect(args: dict[str, object]) -> str:
        nonlocal calls
        calls += 1
        return "result"

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            ToolDefinition(name="effect", description="effect", parameters={}),
            effect,
            required_permissions=frozenset({"write"}),
        )
    )
    journal = DurableJournal(TaskProgress(), lambda: None)
    executor = ToolExecutor(registry)
    call = ToolCall(call_id="id", name="effect", arguments_json="{}")
    allowed = ToolContext(scope="plan", permissions=frozenset({"write"}))
    assert (await executor.execute(call, context=allowed, journal=journal)).ok
    assert (await executor.execute(call, context=allowed, journal=journal)).cached
    with pytest.raises(RecoveryRequired, match="permission_denied"):
        await executor.execute(call, context=ToolContext(scope="plan"), journal=journal)
    assert calls == 1


@pytest.mark.asyncio
async def test_previous_turn_tool_ids_can_be_reused() -> None:
    from agent_runtime.tools.builtin.calculator import calculator_tool

    registry = ToolRegistry()
    registry.register(calculator_tool())
    call = ToolCall(
        call_id="id", name="calculator", arguments_json='{"operation":"add","a":1,"b":2}'
    )
    history = (
        Message(role="user", content="old question"),
        Message(role="assistant", tool_calls=(call,)),
        Message(role="tool", tool_call_id="id", content="3"),
        Message(role="assistant", content="3"),
    )
    client = FakeLLM(
        [Message(role="assistant", tool_calls=(call,)), Message(role="assistant", content="3")]
    )
    assert (
        await AgentLoop(client, registry).run("new question", history=history)
    ).status == "completed"


@pytest.mark.asyncio
async def test_resume_budget_cannot_reset() -> None:
    from agent_runtime.core.state import LoopCheckpoint

    snapshots: list[LoopCheckpoint] = []
    client = FakeLLM([LLMError("failure")])
    await AgentLoop(client, ToolRegistry(), max_steps=1).run("test", on_checkpoint=snapshots.append)
    with pytest.raises(ValueError, match="original max_steps"):
        await AgentLoop(FakeLLM([]), ToolRegistry(), max_steps=2).run(
            "test", checkpoint=snapshots[-1]
        )
    result = await AgentLoop(FakeLLM([]), ToolRegistry(), max_steps=1).run(
        "test", checkpoint=snapshots[-1]
    )
    assert result.status == "max_steps" and result.model_calls == 1
