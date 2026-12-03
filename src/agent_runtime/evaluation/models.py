from typing import Literal

from pydantic import BaseModel, Field

from agent_runtime.observability.models import RunMetrics

Category = Literal["simple", "multi_tool", "long_context", "tool_failure", "recovery", "memory"]


class EvaluationCase(BaseModel):
    case_id: str
    category: Category
    variant: int = Field(ge=0, le=5)


class EvaluationResult(BaseModel):
    case_id: str
    category: Category
    passed: bool
    trace_id: str
    failure: str | None = None
    metrics: RunMetrics
    telemetry_complete: bool
