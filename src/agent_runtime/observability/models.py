"""Versioned, immutable telemetry contracts."""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


class TraceContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    trace_id: str = Field(min_length=1)
    span_id: str = Field(min_length=1)
    parent_span_id: str | None = None
    session_id: str | None = None
    task_id: str | None = None
    step_id: str | None = None


class TraceEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    version: int = 1
    event_id: str
    timestamp: str
    context: TraceContext
    kind: str
    attributes: dict[str, object] = Field(default_factory=dict)


@dataclass
class RunMetrics:
    recovery_attempts: int = 0
    recovery_successes: int = 0
    model_calls: int = 0
    tool_calls: int = 0
    tool_successes: int = 0
    cached_calls: int = 0
    retries: int = 0
    input_tokens: int | None = 0
    output_tokens: int | None = 0
    usage_requests: int = 0
    estimated_cost: str | None = None
    ttft_seconds: float | None = None
    total_latency_seconds: float = 0.0
