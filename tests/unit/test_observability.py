import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.evaluation.cases import ScriptedClient, call
from agent_runtime.llm.client import OpenAICompatibleClient, traced_complete
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.observability.logger import JsonlSink
from agent_runtime.observability.metrics import ModelPricing, summarize
from agent_runtime.observability.models import TraceEvent
from agent_runtime.observability.tracer import Tracer, content, emit
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.errors import TransientToolError
from agent_runtime.tools.executor import ToolExecutor
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ExecutionContext, ExecutionPolicy


@pytest.mark.asyncio
async def test_trace_concurrency_and_metadata(tmp_path: Path) -> None:
    tracer = Tracer(JsonlSink(tmp_path / "trace.jsonl"))

    async def run(identity: str) -> None:
        registry = ToolRegistry()
        registry.register(calculator_tool())
        client = ScriptedClient([call("one", 1, 2), Message(role="assistant", content="SECRET")])
        with tracer.trace(session_id=identity, task_id="task"):
            await asyncio.sleep(0)
            await AgentLoop(client, registry).run("PRIVATE")

    await asyncio.gather(run("a"), run("b"))
    raw = (tmp_path / "trace.jsonl").read_text()
    assert "SECRET" not in raw and "PRIVATE" not in raw
    events = [TraceEvent.model_validate_json(line) for line in raw.splitlines()]
    traces = {e.context.trace_id for e in events}
    assert len(traces) == 2
    for identity in traces:
        subset = [e for e in events if e.context.trace_id == identity]
        assert len({e.context.session_id for e in subset}) == 1
        assert all(e.context.step_id for e in subset if e.kind.startswith(("llm.", "tool.")))
        metrics = summarize(subset)
        assert metrics.model_calls == 2 and metrics.tool_calls == metrics.tool_successes == 1
        assert metrics.input_tokens is None and metrics.estimated_cost is None
    assert summarize(events + events) == summarize(events)


def test_sink_failure_retention_and_opt_in() -> None:
    def broken(event: TraceEvent) -> None:
        raise OSError("private path")

    tracer = Tracer(broken, max_events=2, capture_content=True, content_limit=3)
    with tracer.trace():
        emit("custom", content=content("SECRET"))
    assert len(tracer.events) == 2 and tracer.dropped_events == 1
    assert tracer.sink_errors == 3
    assert tracer.events[1].attributes["content"] == "SEC"
    emit("outside")
    assert len(tracer.events) == 2


@pytest.mark.asyncio
async def test_retry_and_cache_are_not_double_counted() -> None:
    attempts = 0

    async def handler(args: dict[str, object]) -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TransientToolError("temporary")
        return "ok"

    registry = ToolRegistry()
    registry.register(
        replace(
            calculator_tool(),
            handler=handler,
            policy=ExecutionPolicy(retry_safe=True, max_attempts=2, backoff_seconds=0.0),
        )
    )
    executor = ToolExecutor(registry)
    tracer = Tracer()
    with tracer.trace():
        for identity in ("a", "b"):
            result = await executor.execute(
                ToolCall(
                    call_id=identity,
                    name="calculator",
                    arguments_json='{"a":1,"b":2,"operation":"add"}',
                ),
                context=ExecutionContext(scope="s", idempotency_key="same"),
            )
            assert result.ok
    metrics = summarize(tracer.events)
    assert metrics.tool_calls == 2 and metrics.retries == 1 and metrics.cached_calls == 1
    assert attempts == 2


@pytest.mark.asyncio
async def test_cancelled_span_and_context_cleanup() -> None:
    entered = asyncio.Event()

    async def handler(args: dict[str, object]) -> str:
        entered.set()
        await asyncio.Event().wait()
        return "never"

    registry = ToolRegistry()
    registry.register(replace(calculator_tool(), handler=handler))
    executor = ToolExecutor(registry)
    tracer = Tracer()
    with tracer.trace():
        task = asyncio.create_task(executor.execute(call("one", 1, 2).tool_calls[0]))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    end = next(e for e in tracer.events if e.kind == "tool.end")
    assert end.attributes["status"] == "cancelled"
    assert summarize(tracer.events).tool_calls == 1
    before = len(tracer.events)
    emit("outside")
    assert len(tracer.events) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("usage", [True, False])
async def test_provider_usage_and_cost(usage: bool) -> None:
    payload: dict[str, object] = {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "test",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}
        ],
    }
    if usage:
        payload["usage"] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    tracer = Tracer()
    async with AsyncOpenAI(
        api_key="test", http_client=httpx.AsyncClient(transport=transport)
    ) as sdk:
        with tracer.trace():
            await traced_complete(
                OpenAICompatibleClient(sdk, "test"), [Message(role="user", content="hi")], []
            )
    pricing = ModelPricing(input_per_million=Decimal("1"), output_per_million=Decimal("2"))
    metrics = summarize(tracer.events, {"test": pricing})
    assert metrics.input_tokens == (10 if usage else None)
    assert metrics.estimated_cost == ("0.00002" if usage else None)
    assert metrics.ttft_seconds is None
    assert json.dumps([e.model_dump(mode="json") for e in tracer.events])


def test_partial_usage_and_sink_mutation() -> None:
    def mutate(event: TraceEvent) -> None:
        event.attributes["input_tokens"] = 900

    tracer = Tracer(mutate)
    with tracer.trace():
        emit("llm.start")
        emit("llm.usage", model="test", input_tokens=10, output_tokens=5)
        emit("llm.start")
    metric = summarize(
        tracer.events,
        {"test": ModelPricing(input_per_million=Decimal("1"), output_per_million=Decimal("2"))},
    )
    assert metric.usage_requests == 1
    assert metric.input_tokens is None and metric.estimated_cost is None
    assert next(e for e in tracer.events if e.kind == "llm.usage").attributes["input_tokens"] == 10
    with pytest.raises(ValueError, match="currencies"):
        summarize(
            [],
            {
                "a": ModelPricing(
                    input_per_million=Decimal(1), output_per_million=Decimal(1), currency="USD"
                ),
                "b": ModelPricing(
                    input_per_million=Decimal(1), output_per_million=Decimal(1), currency="CNY"
                ),
            },
        )
