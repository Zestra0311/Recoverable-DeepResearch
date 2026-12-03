"""Aggregate actual requests; cached tool results never add retries."""

from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, Field

from agent_runtime.observability.models import RunMetrics, TraceEvent


class ModelPricing(BaseModel):
    input_per_million: Decimal = Field(ge=0, allow_inf_nan=False)
    output_per_million: Decimal = Field(ge=0, allow_inf_nan=False)
    currency: str = "USD"


def summarize(
    events: Sequence[TraceEvent], prices: dict[str, ModelPricing] | None = None
) -> RunMetrics:
    if len({price.currency for price in (prices or {}).values()}) > 1:
        raise ValueError("Cannot aggregate different currencies")
    result = RunMetrics()
    cost = Decimal(0)
    priced = 0
    seen: set[str] = set()
    for event in events:
        if event.event_id in seen:
            continue
        seen.add(event.event_id)
        data = event.attributes
        if event.kind == "recovery.attempt":
            result.recovery_attempts += 1
        elif event.kind == "recovery.result":
            result.recovery_successes += int(data.get("ok") is True)
        elif event.kind == "llm.start":
            result.model_calls += 1
        elif event.kind == "tool.start":
            result.tool_calls += 1
        elif event.kind == "tool.result":
            result.tool_successes += int(data.get("ok") is True)
            cached = data.get("cached") is True
            result.cached_calls += int(cached)
        elif event.kind == "tool.attempt":
            attempt = data.get("attempt")
            result.retries += int(isinstance(attempt, int) and attempt > 1)
        elif event.kind == "llm.usage":
            inp, out = data.get("input_tokens"), data.get("output_tokens")
            if type(inp) is int and type(out) is int and inp >= 0 and out >= 0:
                result.input_tokens = (result.input_tokens or 0) + inp
                result.output_tokens = (result.output_tokens or 0) + out
                result.usage_requests += 1
                model = data.get("model")
                price = (prices or {}).get(str(model))
                if price is not None:
                    cost += (
                        inp * price.input_per_million + out * price.output_per_million
                    ) / 1000000
                    priced += 1
        elif event.kind == "trace.end":
            elapsed = data.get("latency_seconds")
            if isinstance(elapsed, (int, float)):
                result.total_latency_seconds += elapsed
    if result.model_calls and priced == result.usage_requests == result.model_calls:
        result.estimated_cost = str(cost)
    if result.usage_requests != result.model_calls:
        result.input_tokens = result.output_tokens = None
    return result
