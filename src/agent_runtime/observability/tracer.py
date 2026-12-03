"""Task-local spans with bounded retention and failure-isolated sinks."""

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Coroutine, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from functools import wraps
from time import perf_counter
from typing import Any, ParamSpec, TypeVar
from uuid import uuid4

from agent_runtime.observability.models import TraceContext, TraceEvent

P = ParamSpec("P")
R = TypeVar("R")
_active: ContextVar[tuple["Tracer", TraceContext] | None] = ContextVar("trace", default=None)


class Tracer:
    def __init__(
        self,
        sink: Callable[[TraceEvent], None] | None = None,
        *,
        max_events: int = 10000,
        capture_content: bool = False,
        content_limit: int = 2000,
    ) -> None:
        if max_events < 1 or content_limit < 1:
            raise ValueError("Telemetry limits must be positive")
        self.sink = sink
        self.max_events = max_events
        self.capture_content = capture_content
        self.content_limit = content_limit
        self.events: list[TraceEvent] = []
        self.dropped_events = 0
        self.sink_errors = 0

    def record(self, context: TraceContext, kind: str, attributes: dict[str, object]) -> None:
        event = TraceEvent(
            event_id=uuid4().hex,
            timestamp=datetime.now(UTC).isoformat(),
            context=context,
            kind=kind,
            attributes=attributes,
        )
        self.accept(event)

    def accept(self, event: TraceEvent) -> None:
        """Accept a trusted worker event, preserving identity for deduplication."""
        if len(self.events) < self.max_events:
            self.events.append(event.model_copy(deep=True))
        else:
            self.dropped_events += 1
        if self.sink is not None:
            try:
                self.sink(event.model_copy(deep=True))
            except Exception:
                self.sink_errors += 1

    @contextmanager
    def trace(
        self,
        *,
        trace_id: str | None = None,
        session_id: str | None = None,
        task_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> Iterator[TraceContext]:
        context = TraceContext(
            trace_id=trace_id or uuid4().hex,
            span_id=uuid4().hex,
            session_id=session_id,
            task_id=task_id,
            parent_span_id=parent_span_id,
        )
        token = _active.set((self, context))
        try:
            with span("trace") as current:
                assert current is not None
                yield current
        finally:
            _active.reset(token)


def emit(kind: str, **attributes: object) -> None:
    active = _active.get()
    if active is not None:
        active[0].record(active[1], kind, attributes)


def content(value: object) -> str | None:
    active = _active.get()
    if active is None or not active[0].capture_content:
        return None
    return str(value)[: active[0].content_limit]


@contextmanager
def span(
    kind: str, *, session_id: str | None = None, task_id: str | None = None, **attributes: object
) -> Iterator[TraceContext | None]:
    active = _active.get()
    if active is None:
        yield None
        return
    tracer, parent = active
    identity = uuid4().hex
    context = parent.model_copy(
        update={
            "span_id": identity,
            "parent_span_id": parent.parent_span_id if kind == "trace" else parent.span_id,
            "session_id": session_id or parent.session_id,
            "task_id": task_id or parent.task_id,
            "step_id": identity if kind in {"llm", "tool"} else parent.step_id,
        }
    )
    token = _active.set((tracer, context))
    started = perf_counter()
    emit(kind + ".start", **attributes)
    status = "completed"
    try:
        yield context
    except BaseException as exc:
        status = "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed"
        emit(kind + ".error", error_type=type(exc).__name__)
        raise
    finally:
        emit(kind + ".end", status=status, latency_seconds=perf_counter() - started)
        _active.reset(token)


def observed(
    kind: str,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Coroutine[Any, Any, R]]]:
    def decorate(function: Callable[P, Awaitable[R]]) -> Callable[P, Coroutine[Any, Any, R]]:
        signature = inspect.signature(function)

        @wraps(function)
        async def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            if _active.get() is None:
                return await function(*args, **kwargs)
            bound = signature.bind(*args, **kwargs).arguments
            session = bound.get("session_id")
            call = bound.get("call")
            with span(kind, session_id=session if isinstance(session, str) else None):
                if call is not None:
                    emit(
                        "tool.request",
                        call_id=getattr(call, "call_id", None),
                        name=getattr(call, "name", None),
                        content=content(getattr(call, "arguments_json", None)),
                    )
                result = await function(*args, **kwargs)
                attributes: dict[str, object] = {}
                for name in ("status", "error_code", "ok", "cached", "attempts", "call_id"):
                    if hasattr(result, name):
                        attributes[name] = getattr(result, name)
                if kind == "tool":
                    attributes["content"] = content(getattr(result, "content", None))
                emit(kind + ".result", **attributes)
                return result

        return wrapped

    return decorate


def current_context() -> TraceContext | None:
    active = _active.get()
    return active[1] if active is not None else None


def accept_worker_event(event: TraceEvent) -> None:
    active = _active.get()
    if active is not None:
        if event.context.trace_id != active[1].trace_id:
            raise ValueError("Worker trace does not match parent")
        active[0].accept(event)
