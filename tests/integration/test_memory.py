import asyncio
import json
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.engine.interfaces import DBAPICursor, ExecutionContext, _DBAPIAnyExecuteParams

from agent_runtime.context.manager import ContextManager
from agent_runtime.context.token_budget import TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.models import Message
from agent_runtime.memory.extractor import LLMMemoryExtractor
from agent_runtime.memory.manager import MemoryManager
from agent_runtime.memory.models import MemoryCandidate, MemoryConflictError
from agent_runtime.memory.retriever import MemoryRetriever
from agent_runtime.memory.store import MemoryStore
from agent_runtime.session.manager import SessionManager
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolDefinition
from tests.fakes import FakeLLM


def candidate(**changes: object) -> MemoryCandidate:
    values: dict[str, object] = dict(
        category="preference",
        key="coding.language",
        content="Prefer Python for coding",
        importance=0.9,
        durable=True,
        source_event_id="event",
        evidence="Prefer Python for coding",
    )
    return MemoryCandidate.model_validate(values | changes)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[MemoryStore]:
    instance = MemoryStore(tmp_path / "memory.sqlite")
    try:
        yield instance
    finally:
        instance.close()


def test_crud_conflict_isolation_restart(store: MemoryStore, tmp_path: Path) -> None:
    first = store.add("alice", "session", candidate())
    assert store.add("alice", "other", candidate()) == first
    assert store.list("bob") == ()
    with pytest.raises(KeyError):
        store.get("bob", first.key)
    with pytest.raises(MemoryConflictError):
        store.add("alice", "session", candidate(content="Prefer Rust"))
    updated = store.update(
        "alice",
        first.key,
        candidate(content="Prefer Rust"),
        expected_version=1,
        expected_memory_id=first.memory_id,
        session_id="other",
    )
    assert updated.version == 2
    with pytest.raises(MemoryConflictError):
        store.update(
            "alice",
            first.key,
            candidate(),
            expected_version=1,
            expected_memory_id=first.memory_id,
            session_id="session",
        )
    script = (
        "from agent_runtime.memory.store import MemoryStore; import sys; "
        "s=MemoryStore(sys.argv[1]); "
        "assert s.get('alice','coding.language').content == 'Prefer Rust'; s.close()"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "memory.sqlite")],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    with pytest.raises(MemoryConflictError):
        store.delete("alice", first.key, expected_version=1, expected_memory_id=first.memory_id)
    store.delete("alice", first.key, expected_version=2, expected_memory_id=first.memory_id)
    assert MemoryRetriever(store).retrieve("alice", "coding Python") == ()
    replacement = store.add("alice", "new", candidate())
    assert replacement.memory_id != first.memory_id
    with pytest.raises(MemoryConflictError):
        store.delete("alice", first.key, expected_version=1, expected_memory_id=first.memory_id)
    with pytest.raises(MemoryConflictError):
        store.update(
            "alice",
            first.key,
            candidate(),
            expected_version=1,
            expected_memory_id=first.memory_id,
            session_id="new",
        )


def test_concurrent_insert_and_compare_swap(store: MemoryStore, tmp_path: Path) -> None:
    second = MemoryStore(tmp_path / "memory.sqlite")
    try:
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(store.add, "alice", "s", candidate())
            b = pool.submit(second.add, "alice", "s", candidate())
            first, duplicate = a.result(), b.result()
        assert first.memory_id == duplicate.memory_id

        def update(target: MemoryStore, value: str) -> str:
            try:
                target.update(
                    "alice",
                    first.key,
                    candidate(content=value),
                    expected_version=1,
                    expected_memory_id=first.memory_id,
                    session_id="s",
                )
                return "updated"
            except MemoryConflictError:
                return "conflict"

        with ThreadPoolExecutor(2) as pool:
            a2 = pool.submit(update, store, "Rust")
            b2 = pool.submit(update, second, "Go")
            assert sorted([a2.result(), b2.result()]) == ["conflict", "updated"]
        assert store.get("alice", first.key).version == 2
    finally:
        second.close()


def test_retrieval_limits_and_chinese(store: MemoryStore) -> None:
    store.add("alice", "s", candidate())
    store.add("alice", "s", candidate(key="food", content="长期喜欢川菜"))
    retriever = MemoryRetriever(store)
    assert len(retriever.retrieve("alice", "coding Python")) == 1
    assert len(retriever.retrieve("alice", "川菜")) == 1
    assert retriever.retrieve("alice", "astronomy") == ()
    assert retriever.retrieve("bob", "Python") == ()
    assert retriever.retrieve("alice", "Python", max_bytes=1) == ()
    assert retriever.retrieve("alice", "Python", limit=0) == ()
    with pytest.raises(ValueError):
        retriever.retrieve("alice", "Python", min_score=float("nan"))


@pytest.mark.parametrize(
    "changes",
    [
        dict(importance=float("nan")),
        dict(key="bad key"),
        dict(content=" "),
        dict(durable="false"),
        dict(category="temporary"),
    ],
)
def test_candidate_validation(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        candidate(**changes)


class EvidenceExtractor:
    async def extract(self, sources: Mapping[str, str]) -> tuple[MemoryCandidate, ...]:
        event, text = next(iter(sources.items()))
        return (
            candidate(source_event_id=event, evidence=text),
            candidate(key="temporary", durable=False, source_event_id=event, evidence=text),
            candidate(key="unimportant", importance=0.1, source_event_id=event, evidence=text),
            candidate(key="invented", source_event_id="other-user"),
            candidate(key="bad.quote", source_event_id=event, evidence="not in source"),
        )


@pytest.mark.asyncio
async def test_cross_session_context_learning_and_failure(
    store: MemoryStore, tmp_path: Path
) -> None:
    repo = SessionRepository(tmp_path / "sessions.sqlite")
    try:
        memory = MemoryManager(store, EvidenceExtractor())
        fake = FakeLLM([Message(role="assistant", content="OK")] * 3)
        manager = SessionManager(repo, AgentLoop(fake, ToolRegistry()), memory=memory)
        s1, s2, s3 = repo.create("alice"), repo.create("alice"), repo.create("bob")
        with pytest.raises(ValueError):
            await memory.learn(repo, s1.session_id, "alice")
        await manager.run(s1.session_id, "alice", "Prefer Python for coding")
        learned = await memory.learn(repo, s1.session_id, "alice")
        assert len(learned.stored) == 1 and learned.rejected == 4
        assert (await memory.learn(repo, s1.session_id, "alice")).stored == learned.stored
        store.update(
            "alice",
            "coding.language",
            candidate(content="Prefer Rust"),
            expected_version=1,
            expected_memory_id=learned.stored[0].memory_id,
            session_id="s",
        )
        assert len((await memory.learn(repo, s1.session_id, "alice")).conflicts) == 1
        await manager.run(s2.session_id, "alice", "coding language?")
        assert "Prefer Rust" in str(fake.requests[-1])
        assert fake.requests[-1][0].role == "system"
        await manager.run(s3.session_id, "bob", "coding language?")
        assert "Prefer Rust" not in str(fake.requests[-1])
        failing = MemoryManager(store, LLMMemoryExtractor(FakeLLM([RuntimeError("offline")])))
        with pytest.raises(RuntimeError):
            await failing.learn(repo, s1.session_id, "alice")
        assert repo.get(s1.session_id, "alice").active_run is None
        assert len(repo.history(s1.session_id, "alice")) == 2
        with pytest.raises(KeyError):
            await memory.learn(repo, s1.session_id, "bob")
    finally:
        repo.close()


@pytest.mark.asyncio
async def test_llm_extraction_contract_and_budgets() -> None:
    fake = FakeLLM(
        [Message(role="assistant", content=json.dumps({"candidates": [candidate().model_dump()]}))]
    )
    assert len(await LLMMemoryExtractor(fake).extract({"event": "Prefer Python for coding"})) == 1
    assert len(fake.requests) == 1
    with pytest.raises(ValueError):
        await LLMMemoryExtractor(fake, max_input_bytes=1).extract({"e": "x"})
    assert len(fake.requests) == 1
    assert await LLMMemoryExtractor(fake).extract({}) == ()
    with pytest.raises(ValidationError):
        await LLMMemoryExtractor(FakeLLM([Message(role="assistant", content="invalid")])).extract(
            {"e": "x"}
        )


class WaitingLLM:
    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


@pytest.mark.asyncio
async def test_extraction_timeout_and_cancellation() -> None:
    with pytest.raises(TimeoutError):
        await LLMMemoryExtractor(WaitingLLM(), timeout=0.01).extract({"e": "x"})
    task = asyncio.create_task(LLMMemoryExtractor(WaitingLLM()).extract({"e": "x"}))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_memory_is_optional_when_context_is_full() -> None:
    budget = TokenBudget(window=1100, output_reserve=0, framing_margin=0)
    messages = (Message(role="system", content="Instructions"), Message(role="user", content="Hi"))
    context = ContextManager(budget, objective="Keep this", memories=("x" * 2000,))
    assembled = context.assemble(messages, ())
    assert budget.estimate(assembled, ()) <= budget.input_limit
    assert "Keep this" in str(assembled) and "x" * 2000 not in str(assembled)


def test_update_transaction_rollback(store: MemoryStore) -> None:
    old = store.add("alice", "s", candidate())

    def fail(
        conn: Connection,
        cursor: DBAPICursor,
        statement: str,
        parameters: _DBAPIAnyExecuteParams,
        context: ExecutionContext | None,
        executemany: bool,
    ) -> None:
        if statement.startswith("UPDATE memories"):
            raise RuntimeError("injected storage failure")

    event.listen(store._engine, "after_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError, match="injected"):
            store.update(
                "alice",
                old.key,
                candidate(content="Rust"),
                expected_version=1,
                expected_memory_id=old.memory_id,
                session_id="s",
            )
    finally:
        event.remove(store._engine, "after_cursor_execute", fail)
    assert store.get("alice", old.key) == old


@pytest.mark.asyncio
async def test_failed_run_cannot_be_learned(store: MemoryStore, tmp_path: Path) -> None:
    from agent_runtime.core.exceptions import LLMError

    repo = SessionRepository(tmp_path / "failed.sqlite")
    try:
        session = repo.create("alice")
        manager = SessionManager(repo, AgentLoop(FakeLLM([LLMError("failed")]), ToolRegistry()))
        assert (await manager.run(session.session_id, "alice", "temporary")).status == "failed"
        with pytest.raises(ValueError):
            await MemoryManager(store, EvidenceExtractor()).learn(repo, session.session_id, "alice")
        assert store.list("alice") == ()
    finally:
        repo.close()
