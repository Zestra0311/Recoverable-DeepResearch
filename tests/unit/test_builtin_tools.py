import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from agent_runtime.tools.builtin.calculator import calculate
from agent_runtime.tools.builtin.datetime import datetime_tool

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("add", 9),
        ("subtract", 3),
        ("multiply", 18),
        ("divide", 2),
    ],
)
async def test_arithmetic(operation: str, expected: float) -> None:
    assert json.loads(await calculate({"operation": operation, "a": 6, "b": 3})) == {
        "result": expected
    }


@pytest.mark.parametrize(
    "arguments",
    [
        {"operation": "eval", "a": 1, "b": 2},
        {"operation": "add", "a": "1", "b": 2},
        {"operation": "add", "a": True, "b": 2},
        {"operation": "add", "a": float("inf"), "b": 2},
        {"operation": "add", "a": float("nan"), "b": 2},
        {"operation": "add", "a": 1},
        {"operation": "add", "a": 1, "b": 2, "extra": 3},
    ],
)
async def test_invalid_arithmetic(arguments: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        await calculate(arguments)


async def test_arithmetic_failures() -> None:
    with pytest.raises(ZeroDivisionError):
        await calculate({"operation": "divide", "a": 1, "b": 0})
    with pytest.raises(ValueError):
        await calculate({"operation": "multiply", "a": 1e308, "b": 1e308})


async def test_clock_normalizes_to_utc() -> None:
    def clock() -> datetime:
        return datetime(2027, 1, 1, 1, tzinfo=timezone(timedelta(hours=8)))

    tool = datetime_tool(clock)
    result = json.loads(await tool.handler({}))
    assert result == {
        "iso": "2026-12-31T17:00:00+00:00",
        "timezone": "UTC",
        "year": 2026,
        "month": 12,
        "day": 31,
    }
    with pytest.raises(ValidationError):
        await tool.handler({"timezone": "local"})


async def test_clock_requires_timezone() -> None:
    with pytest.raises(ValueError):
        await datetime_tool(lambda: datetime(2026, 1, 1)).handler({})
    assert (
        json.loads(await datetime_tool(lambda: datetime(2026, 1, 1, tzinfo=UTC)).handler({}))[
            "year"
        ]
        == 2026
    )
