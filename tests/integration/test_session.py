import asyncio
import subprocess
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
from sqlalchemy.engine import Connection

from agent_runtime.context.token_budget import ContextBudgetError, TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.core.exceptions import LLMError
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.session.events import EventType
from agent_runtime.session.manager import SessionManager
from agent_runtime.session.repository import SessionBusyError, SessionRepository
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import RegisteredTool, ToolDefinition
from tests.fakes import FakeLLM


@pytest.fixture
def repository(tmp_path: Path) -> Iterator[SessionRepository]:
    repo = SessionRepository(tmp_path / "test.sqlite")
    try:
        yield repo
    finally:
        repo.close()


@pytest.mark.asyncio
async def test_multiturn_isolation_and_restart(
    repository: SessionRepository, tmp_path: Path
) -> None:
    first, other = repository.create("alice"), repository.create("bob")
    fake = FakeLLM(
        [
            Message(role="assistant", content="remembered"),
            Message(role="assistant", content="continued"),
        ]
    )
    manager = SessionManager(repository, AgentLoop(fake, ToolRegistry()))
    await manager.run(first.session_id, "alice", "my name is Ada")
    await manager.run(first.session_id, "alice", "what is my name?")
    assert "my name is Ada" in str(fake.requests[1])
    assert repository.history(other.session_id, "bob") == ()
    with pytest.raises(KeyError):
        repository.events(first.session_id, "bob")
    events = repository.events(first.session_id, "alice")
    assert [e.sequence for e in events] == list(range(1, 9))
    assert len({e.event_id for e in events}) == 8
    script = (
        "from agent_runtime.session.repository import SessionRepository; import sys; "
        "r=SessionRepository(sys.argv[1]); "
        "assert len(r.history(sys.argv[2], 'alice')) == 4; r.close()"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "test.sqlite"), first.session_id],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_ownership_across_connections_and_explicit_abandon(
    repository: SessionRepository,
    tmp_path: Path,
) -> None:
    session = repository.create("alice")
    run = repository.start(session.session_id, "alice")
    second = SessionRepository(tmp_path / "test.sqlite")
    try:
        with pytest.raises(SessionBusyError):
            second.start(session.session_id, "alice")
        with pytest.raises(SessionBusyError):
            second.finish(session.session_id, "alice", "wrong", "completed")
        assert len(second.events(session.session_id, "alice")) == 1
        second.finish(session.session_id, "alice", run, "abandoned")
        replacement = second.start(session.session_id, "alice")
        second.finish(session.session_id, "alice", replacement, "completed")
    finally:
        second.close()


@pytest.mark.asyncio
async def test_tool_event_is_durable_before_execution(repository: SessionRepository) -> None:
    session = repository.create("u")
    executed = 0

    async def handler(arguments: dict[str, object]) -> str:
        nonlocal executed
        executed += 1
        events = repository.events(session.session_id, "u")
        assert events[-1].kind == "tool_call"
        assert events[-2].kind == "assistant_message"
        return "ok"

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(ToolDefinition(name="test", description="test", parameters={}), handler)
    )
    fake = FakeLLM(
        [
            Message(
                role="assistant",
                tool_calls=(
                    ToolCall(
                        call_id="1",
                        name="test",
                        arguments_json="{}",
                    ),
                ),
            ),
            Message(role="assistant", content="done"),
        ]
    )
    result = await SessionManager(repository, AgentLoop(fake, registry)).run(
        session.session_id, "u", "go"
    )
    assert result.status == "completed" and executed == 1
    assert repository.history(session.session_id, "u") == result.messages[1:]
    assert [e.kind for e in repository.events(session.session_id, "u")] == [
        "task_started",
        "user_message",
        "assistant_message",
        "tool_call",
        "tool_result",
        "assistant_message",
        "task_completed",
    ]


@pytest.mark.asyncio
async def test_errors_and_budget_release_session(repository: SessionRepository) -> None:
    session = repository.create("u")
    fake = FakeLLM([LLMError("failed")])
    manager = SessionManager(repository, AgentLoop(fake, ToolRegistry()))
    assert (await manager.run(session.session_id, "u", "hello")).status == "failed"
    assert repository.history(session.session_id, "u") == ()
    assert repository.get(session.session_id, "u").active_run is None

    manager.budget = TokenBudget(300, 100, 100)
    with pytest.raises(ContextBudgetError):
        await manager.run(session.session_id, "u", "large" * 1000)
    assert len(fake.requests) == 1
    assert repository.get(session.session_id, "u").active_run is None
    count = len(repository.events(session.session_id, "u"))
    with pytest.raises(ValueError):
        await manager.run(session.session_id, "u", "")
    assert len(repository.events(session.session_id, "u")) == count


def test_start_transaction_rolls_back(
    repository: SessionRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = repository.create("u")
    original = repository._append

    def fail_after_insert(
        conn: Connection,
        session_id: str,
        run_id: str,
        entries: Sequence[tuple[EventType, dict[str, object]]],
    ) -> None:
        original(conn, session_id, run_id, entries)
        raise OSError("injected transaction failure")

    monkeypatch.setattr(repository, "_append", fail_after_insert)
    with pytest.raises(OSError):
        repository.start(session.session_id, "u")
    assert repository.get(session.session_id, "u").active_run is None
    assert repository.events(session.session_id, "u") == ()


def test_process_exit_preserves_active_run(tmp_path: Path) -> None:
    path = tmp_path / "crashed.sqlite"
    script = (
        "from agent_runtime.session.repository import SessionRepository; import sys, os; "
        "r=SessionRepository(sys.argv[1]); s=r.create('u'); r.start(s.session_id, 'u'); "
        "print(s.session_id, flush=True); os._exit(0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(path)], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == 0, result.stderr
    repository = SessionRepository(path)
    try:
        session_id = result.stdout.strip()
        assert repository.get(session_id, "u").active_run is not None
        assert repository.events(session_id, "u")[0].kind == "task_started"
        with pytest.raises(SessionBusyError):
            repository.start(session_id, "u")
    finally:
        repository.close()


@pytest.mark.asyncio
async def test_storage_failure_prevents_tool_side_effect(
    repository: SessionRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = repository.create("u")
    calls: list[str] = []
    original = repository.record

    def fail(session_id: str, user_id: str, run_id: str, message: Message) -> None:
        if message.role == "assistant":
            raise OSError("disk unavailable")
        original(session_id, user_id, run_id, message)

    async def handler(arguments: dict[str, object]) -> str:
        calls.append("executed")
        return "ok"

    monkeypatch.setattr(repository, "record", fail)
    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            ToolDefinition(name="test", description="test", parameters={}),
            handler,
        )
    )
    fake = FakeLLM(
        [
            Message(
                role="assistant",
                tool_calls=(ToolCall(call_id="1", name="test", arguments_json="{}"),),
            )
        ]
    )
    with pytest.raises(OSError):
        await SessionManager(repository, AgentLoop(fake, registry)).run(
            session.session_id, "u", "go"
        )
    assert not calls
    assert repository.events(session.session_id, "u")[-1].payload == {"status": "failed"}


@pytest.mark.asyncio
async def test_cancellation_and_concurrent_session_run(repository: SessionRepository) -> None:
    started = asyncio.Event()

    class WaitingClient:
        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
        ) -> Message:
            started.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    session = repository.create("u")
    manager = SessionManager(repository, AgentLoop(WaitingClient(), ToolRegistry()))
    task = asyncio.create_task(manager.run(session.session_id, "u", "wait"))
    await asyncio.wait_for(started.wait(), timeout=2)
    with pytest.raises(SessionBusyError):
        await manager.run(session.session_id, "u", "conflict")
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert repository.events(session.session_id, "u")[-1].payload == {"status": "cancelled"}
    assert repository.get(session.session_id, "u").active_run is None
