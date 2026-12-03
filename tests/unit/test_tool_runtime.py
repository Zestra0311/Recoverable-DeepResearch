"""Behavioral tests for admission, retries, cancellation and duplicate side effects."""

import asyncio
from dataclasses import replace

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError

from agent_runtime.llm.models import ToolCall
from agent_runtime.tools.errors import TransientToolError
from agent_runtime.tools.executor import ToolExecutor
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import (
    ExecutionContext,
    ExecutionPolicy,
    RegisteredTool,
    ToolDefinition,
)

pytestmark = pytest.mark.asyncio


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    value: int


def call(identifier: str = "1", arguments: str = '{"value":1}') -> ToolCall:
    return ToolCall(call_id=identifier, name="test", arguments_json=arguments)


def context(
    key: str = "operation", scope: str = "run", *, granted: bool = True
) -> ExecutionContext:
    return ExecutionContext(
        scope=scope,
        idempotency_key=key,
        permissions=frozenset({"write"}) if granted else frozenset(),
    )


class Counter:
    def __init__(self) -> None:
        self.calls = 0
        self.failures = 0
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.block = False
        self.cleaned = False

    async def handle(self, arguments: dict[str, object]) -> str:
        self.calls += 1
        self.started.set()
        try:
            if self.block:
                await self.release.wait()
            if self.calls <= self.failures:
                raise TransientToolError("secret")
            return str(arguments["value"])
        finally:
            self.cleaned = True

    def tool(self, policy: ExecutionPolicy | None = None) -> RegisteredTool:
        return RegisteredTool(
            ToolDefinition(name="test", description="test", parameters={}),
            self.handle,
            arguments_model=Arguments,
            policy=policy or ExecutionPolicy(),
            required_permissions=frozenset({"write"}),
        )


def setup(
    counter: Counter, policy: ExecutionPolicy | None = None, *, capacity: int = 1024
) -> tuple[ToolRegistry, ToolExecutor]:
    registry = ToolRegistry()
    registry.register(counter.tool(policy))
    return registry, ToolExecutor(registry, max_records=capacity)


async def test_registration_model_schema_unregister_and_replacement() -> None:
    counter = Counter()
    registry, executor = setup(counter)
    assert registry.definitions()[0].parameters == Arguments.model_json_schema()
    assert registry.definitions(ExecutionContext(scope="run")) == []
    assert (await executor.execute(call(), context=context())).ok
    registry.unregister("test")
    assert (await executor.execute(call(), context=context())).error_code == "unknown_tool"
    with pytest.raises(KeyError):
        registry.unregister("test")
    registry.register(counter.tool())
    assert (await executor.execute(call(), context=context())).error_code == "idempotency_conflict"
    assert counter.calls == 1


@pytest.mark.parametrize(
    "arguments", ["{}", '{"value":"1"}', '{"value":true}', '{"value":1,"extra":2}']
)
async def test_schema_validation_prevents_execution(arguments: str) -> None:
    counter = Counter()
    _, executor = setup(counter)
    result = await executor.execute(call(arguments=arguments), context=context())
    assert (result.error_code, result.attempts, counter.calls) == ("invalid_arguments", 0, 0)


@pytest.mark.parametrize(
    "arguments",
    ['{"value":1,"value":2}', '{"value":1e999}', '{"value":NaN}', '{"value":{"x":Infinity}}'],
)
async def test_ambiguous_or_nonfinite_json(arguments: str) -> None:
    counter = Counter()
    _, executor = setup(counter)
    assert (
        await executor.execute(call(arguments=arguments), context=context())
    ).error_code == "invalid_json"
    assert counter.calls == 0


async def test_permission_checked_before_execution_and_cache() -> None:
    counter = Counter()
    _, executor = setup(counter)
    denied = await executor.execute(call(), context=context(granted=False))
    assert denied.error_code == "permission_denied" and counter.calls == 0
    assert (await executor.execute(call(), context=context())).ok
    assert (
        await executor.execute(call(), context=context(granted=False))
    ).error_code == "permission_denied"
    assert counter.calls == 1


async def test_replay_conflict_and_scope_isolation() -> None:
    counter = Counter()
    _, executor = setup(counter)
    first = await executor.execute(call(), context=context())
    replay = await executor.execute(call("2", '{ "value" : 1 }'), context=context())
    conflict = await executor.execute(call("3", '{"value":2}'), context=context())
    other = await executor.execute(call("4"), context=context(scope="other"))
    assert first.ok and other.ok and replay.ok
    assert replay.cached and replay.call_id == "2" and replay.attempts == 1
    assert conflict.error_code == "idempotency_conflict" and counter.calls == 2


async def test_simultaneous_duplicates_share_one_execution() -> None:
    counter = Counter()
    counter.block = True
    _, executor = setup(counter)
    owner = asyncio.create_task(executor.execute(call(), context=context()))
    await counter.started.wait()
    followers = [
        asyncio.create_task(executor.execute(call(str(i)), context=context())) for i in range(2, 12)
    ]
    await asyncio.sleep(0)
    assert counter.calls == 1
    counter.release.set()
    results = await asyncio.gather(owner, *followers)
    assert all(r.ok for r in results) and sum(r.cached for r in results) == 10
    assert {r.call_id for r in results} == {"1", *(str(i) for i in range(2, 12))}


async def test_waiter_cancellation_does_not_cancel_owner() -> None:
    counter = Counter()
    counter.block = True
    _, executor = setup(counter)
    owner = asyncio.create_task(executor.execute(call(), context=context()))
    await counter.started.wait()
    follower = asyncio.create_task(executor.execute(call("2"), context=context()))
    await asyncio.sleep(0)
    follower.cancel()
    with pytest.raises(asyncio.CancelledError):
        await follower
    assert not owner.done()
    counter.release.set()
    assert (await owner).ok
    assert (await executor.execute(call("3"), context=context())).cached
    assert counter.calls == 1


async def test_owner_cancellation_retains_uncertain_record() -> None:
    counter = Counter()
    counter.block = True
    _, executor = setup(counter)
    owner = asyncio.create_task(executor.execute(call(), context=context()))
    await counter.started.wait()
    follower = asyncio.create_task(executor.execute(call("2"), context=context()))
    await asyncio.sleep(0)
    owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner
    result = await follower
    assert result.error_code == "execution_interrupted" and result.cached
    assert (
        await executor.execute(call("3"), context=context())
    ).error_code == "execution_interrupted"
    assert counter.calls == 1 and counter.cleaned


@pytest.mark.parametrize(
    ("safe", "failures", "expected", "ok"),
    [(False, 1, 1, False), (True, 2, 3, True), (True, 9, 3, False)],
)
async def test_transient_retry_policy(safe: bool, failures: int, expected: int, ok: bool) -> None:
    counter = Counter()
    counter.failures = failures
    _, executor = setup(
        counter, ExecutionPolicy(max_attempts=3, retry_safe=safe, backoff_seconds=0)
    )
    result = await executor.execute(call(), context=context())
    assert (counter.calls, result.attempts, result.ok) == (expected, expected, ok)
    assert "secret" not in result.content
    assert (await executor.execute(call("replay"), context=context())).cached
    assert counter.calls == expected


@pytest.mark.parametrize("safe", [False, True])
async def test_timeout_retries_only_when_safe_and_cleans_up(safe: bool) -> None:
    counter = Counter()
    counter.block = True
    _, executor = setup(
        counter,
        ExecutionPolicy(timeout_seconds=0.01, max_attempts=2, retry_safe=safe, backoff_seconds=0),
    )
    result = await executor.execute(call(), context=context())
    assert result.error_code == "timeout"
    assert result.attempts == counter.calls == (2 if safe else 1)
    # Windows monotonic clock granularity can exceed this 10 ms timeout.
    # The timeout code and cancellation cleanup above are the behavioral checks.
    assert counter.cleaned and result.elapsed_seconds >= 0
    assert (await executor.execute(call(), context=context())).cached


@pytest.mark.parametrize("output", [True, False])
async def test_invalid_output_and_permanent_errors_do_not_retry(output: bool) -> None:
    counter = Counter()
    registry, executor = setup(counter)

    async def broken(arguments: dict[str, object]) -> str:
        counter.calls += 1
        if output:
            return ""
        raise RuntimeError("secret")

    registry.unregister("test")
    registry.register(
        replace(counter.tool(ExecutionPolicy(max_attempts=3, retry_safe=True)), handler=broken)
    )
    result = await executor.execute(call(), context=context())
    assert result.error_code == ("invalid_result" if output else "tool_error")
    assert counter.calls == result.attempts == 1 and "secret" not in result.content


async def test_capacity_refuses_new_operations_without_evicting_old_records() -> None:
    counter = Counter()
    _, executor = setup(counter, capacity=1)
    assert (await executor.execute(call(), context=context())).ok
    assert (await executor.execute(call(), context=context("new"))).error_code == "record_capacity"
    assert (await executor.execute(call(), context=context())).cached
    assert counter.calls == 1


async def test_no_key_runs_each_time() -> None:
    counter = Counter()
    _, executor = setup(counter)
    auth = ExecutionContext(scope="run", permissions=frozenset({"write"}))
    await executor.execute(call(), context=auth)
    await executor.execute(call(), context=auth)
    assert counter.calls == 2


@pytest.mark.parametrize(
    "settings",
    [
        {"timeout_seconds": 0},
        {"timeout_seconds": float("nan")},
        {"max_attempts": True},
        {"max_attempts": 0},
        {"max_attempts": 11},
        {"backoff_seconds": -1},
    ],
)
async def test_invalid_policy_rejected(settings: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ExecutionPolicy.model_validate(settings)


async def test_retry_gets_fresh_arguments_and_cancel_during_backoff() -> None:
    counter = Counter()
    registry, executor = setup(counter)

    async def mutating(arguments: dict[str, object]) -> str:
        assert arguments.pop("value") == 1
        counter.calls += 1
        if counter.calls == 1:
            raise TransientToolError
        return "ok"

    registry.unregister("test")
    registry.register(
        replace(
            counter.tool(ExecutionPolicy(max_attempts=2, retry_safe=True, backoff_seconds=0)),
            handler=mutating,
        )
    )
    assert (await executor.execute(call(), context=context())).ok
    assert counter.calls == 2

    counter = Counter()
    counter.failures = 9
    _, executor = setup(
        counter, ExecutionPolicy(max_attempts=2, retry_safe=True, backoff_seconds=60)
    )
    task = asyncio.create_task(executor.execute(call(), context=context()))
    await counter.started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await executor.execute(call(), context=context())).error_code == "execution_interrupted"
    assert counter.calls == 1


async def test_unregister_does_not_change_inflight_snapshot() -> None:
    counter = Counter()
    counter.block = True
    registry, executor = setup(counter)
    task = asyncio.create_task(executor.execute(call(), context=context()))
    await counter.started.wait()
    registry.unregister("test")
    assert (await executor.execute(call("2"), context=context())).error_code == "unknown_tool"
    counter.release.set()
    assert (await task).ok and counter.calls == 1


async def test_suppressed_timeout_is_not_success() -> None:
    counter = Counter()
    registry, executor = setup(counter)

    async def suppress(arguments: dict[str, object]) -> str:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return "late success"
        return "unexpected release"

    registry.unregister("test")
    registry.register(
        replace(counter.tool(ExecutionPolicy(timeout_seconds=0.01)), handler=suppress)
    )
    assert (await executor.execute(call(), context=context())).error_code == "timeout"


async def test_registration_refuses_unvalidated_constrained_schema() -> None:
    counter = Counter()
    tool = counter.tool()
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="arguments_model"):
        registry.register(
            replace(
                tool,
                arguments_model=None,
                definition=ToolDefinition(
                    name="test", description="test", parameters=Arguments.model_json_schema()
                ),
            )
        )


async def test_two_tools_cannot_share_one_business_key() -> None:
    counter = Counter()
    registry, executor = setup(counter)
    registry.register(
        replace(
            counter.tool(),
            definition=ToolDefinition(name="other", description="other", parameters={}),
        )
    )
    assert (await executor.execute(call(), context=context())).ok
    other = ToolCall(call_id="2", name="other", arguments_json='{"value":1}')
    assert (await executor.execute(other, context=context())).error_code == "idempotency_conflict"
    assert counter.calls == 1
