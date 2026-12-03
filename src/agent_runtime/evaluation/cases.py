"""36 fixed, versioned scenarios; real runtime and scripted model decisions."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from agent_runtime.context.manager import ContextManager
from agent_runtime.context.token_budget import ContextBudgetError, TokenBudget
from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.evaluation.models import Category, EvaluationCase
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.memory.models import MemoryCandidate
from agent_runtime.memory.retriever import MemoryRetriever
from agent_runtime.memory.store import MemoryStore
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.errors import TransientToolError
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ExecutionPolicy, ToolDefinition

CATEGORIES: tuple[Category, ...] = (
    "simple",
    "multi_tool",
    "long_context",
    "tool_failure",
    "recovery",
    "memory",
)
CASES = tuple(
    EvaluationCase(case_id=f"{category}-{i + 1}", category=category, variant=i)
    for category in CATEGORIES
    for i in range(6)
)


class ScriptedClient:
    def __init__(self, replies: Sequence[Message]) -> None:
        self.replies = list(replies)
        self.requests: list[tuple[Message, ...]] = []

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        self.requests.append(tuple(messages))
        return self.replies.pop(0)


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise AssertionError(reason)


def call(
    identity: str,
    a: int,
    b: int,
    operation: str = "add",
    *,
    name: str = "calculator",
    raw: str | None = None,
) -> Message:
    return Message(
        role="assistant",
        tool_calls=(
            ToolCall(
                call_id=identity,
                name=name,
                arguments_json=raw
                if raw is not None
                else json.dumps(dict(a=a, b=b, operation=operation)),
            ),
        ),
    )


async def execute_case(case: EvaluationCase, directory: Path) -> None:
    i = case.variant
    registry = ToolRegistry()
    registry.register(calculator_tool())
    if case.category in {"simple", "multi_tool"}:
        operations = ("add", "subtract", "multiply", "divide", "add", "multiply")
        a, b = i + 6, i + 1
        op = operations[i]
        expected = {"add": a + b, "subtract": a - b, "multiply": a * b, "divide": a / b}[op]
        replies = [call("first", a, b, op)]
        if case.category == "multi_tool":
            replies.append(call("second", i + 2, 3, "multiply"))
        replies.append(Message(role="assistant", content="done"))
        client = ScriptedClient(replies)
        result = await AgentLoop(client, registry).run("compute")
        values = [json.loads(m.content or "{}") for m in result.messages if m.role == "tool"]
        require(result.status == "completed", "loop did not complete")
        require(json.loads(values[0]["content"])["result"] == expected, "incorrect arithmetic")
        require(len(values) == (2 if case.category == "multi_tool" else 1), "wrong tool count")
        if len(values) == 2:
            require(json.loads(values[1]["content"])["result"] == (i + 2) * 3, "second tool failed")
        require(client.requests[-1][-1].role == "tool", "tool result not sent to model")
    elif case.category == "long_context":
        budget = TokenBudget(window=2400, output_reserve=200, framing_margin=100)
        history = tuple(
            m
            for _ in range(i + 4)
            for m in (
                Message(role="user", content="old " * (100 + i * 20)),
                Message(role="assistant", content="previous " * 60),
            )
        )
        client = ScriptedClient([Message(role="assistant", content="done")])
        loop = AgentLoop(client, ToolRegistry())
        manager = ContextManager(budget, "retain-goal", ("retain-constraint",))
        if i == 5:
            try:
                await loop.run("oversized " * 1000, history=history, context_manager=manager)
            except ContextBudgetError:
                require(not client.requests, "oversized request reached model")
            else:
                raise AssertionError("required input was not rejected")
        else:
            await loop.run("latest question", history=history, context_manager=manager)
            assembled = client.requests[0]
            require(budget.estimate(assembled, ()) <= budget.input_limit, "budget exceeded")
            require(len(assembled) < len(history), "history not compacted")
            require(
                "retain-goal" in str(assembled) and "retain-constraint" in str(assembled),
                "lost task",
            )
            require(assembled[-1].content == "latest question", "lost current question")
    elif case.category == "tool_failure":
        expected_code: str | None = (
            "invalid_json",
            "invalid_arguments",
            "unknown_tool",
            "tool_error",
            "timeout",
            None,
        )[i]
        request = call("bad", 1, 0, "divide")
        if i == 0:
            request = call("bad", 1, 2, raw="{bad")
        elif i == 1:
            request = call("bad", 1, 2, raw='{"a": "bad"}')
        elif i == 2:
            request = call("bad", 1, 2, name="missing")
        elif i in (4, 5):
            attempts = 0

            async def handler(args: dict[str, object]) -> str:
                nonlocal attempts
                attempts += 1
                if i == 4:
                    await asyncio.sleep(1)
                elif attempts == 1:
                    raise TransientToolError("temporary")
                return "recovered"

            registry = ToolRegistry()
            registry.register(
                replace(
                    calculator_tool(),
                    handler=handler,
                    policy=ExecutionPolicy(
                        timeout_seconds=0.01, retry_safe=i == 5, max_attempts=2, backoff_seconds=0.0
                    ),
                )
            )
        client = ScriptedClient([request, Message(role="assistant", content="handled")])
        result = await AgentLoop(client, registry).run("handle failure")
        value = json.loads(next(m.content or "{}" for m in result.messages if m.role == "tool"))
        require(value["error_code"] == expected_code, "wrong error classification")
        require(value["ok"] == (i == 5), "wrong outcome")
        require(result.status == "completed", "failure did not return to model")
        if i == 5:
            require(value["attempts"] == 2, "retry not performed")
    elif case.category == "memory":
        store = MemoryStore(directory / "memory.sqlite")
        try:
            record = store.add(
                "alice",
                "earlier-session",
                MemoryCandidate(
                    category="preference",
                    key="coding.language",
                    content="Prefer Python",
                    importance=0.9,
                    durable=True,
                    source_event_id="event",
                    evidence="Prefer Python",
                ),
            )
            if i == 4:
                store.update(
                    "alice",
                    record.key,
                    MemoryCandidate(
                        category="preference",
                        key=record.key,
                        content="Prefer Rust",
                        importance=0.9,
                        durable=True,
                        source_event_id="new",
                        evidence="Prefer Rust",
                    ),
                    expected_version=record.version,
                    expected_memory_id=record.memory_id,
                    session_id="new-session",
                )
            if i == 5:
                store.delete(
                    "alice",
                    record.key,
                    expected_version=record.version,
                    expected_memory_id=record.memory_id,
                )
            if i == 3:
                store.close()
                store = MemoryStore(directory / "memory.sqlite")
            memories = MemoryRetriever(store).retrieve(
                "bob" if i == 1 else "alice", "astronomy" if i == 2 else "coding language"
            )
            require(bool(memories) == (i in (0, 3, 4)), "incorrect memory relevance or isolation")
            if i == 4:
                require("Rust" in str(memories) and "Python" not in str(memories), "stale memory")
            client = ScriptedClient([Message(role="assistant", content="done")])
            await AgentLoop(client, ToolRegistry()).run(
                "coding language", context_manager=ContextManager(memories=memories)
            )
            if memories:
                require(
                    ("Rust" if i == 4 else "Python") in str(client.requests[0]),
                    "memory not injected",
                )
        finally:
            store.close()
    else:
        from agent_runtime.evaluation.recovery_cases import recovery_case

        await recovery_case(i, directory)
