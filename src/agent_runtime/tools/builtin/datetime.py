"""UTC time with an injectable aware clock for deterministic tests."""

import json
from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from agent_runtime.tools.schemas import RegisteredTool, ToolDefinition


class DatetimeArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def utc_now() -> datetime:
    return datetime.now(UTC)


def datetime_tool(clock: Callable[[], datetime] = utc_now) -> RegisteredTool:
    async def current_time(arguments: dict[str, object]) -> str:
        DatetimeArguments.model_validate(arguments)
        instant = clock()
        if instant.utcoffset() is None:
            raise ValueError("Clock must return a timezone-aware datetime")
        instant = instant.astimezone(UTC)
        return json.dumps(
            {
                "iso": instant.isoformat(),
                "timezone": "UTC",
                "year": instant.year,
                "month": instant.month,
                "day": instant.day,
            }
        )

    return RegisteredTool(
        ToolDefinition(
            name="datetime",
            description="Get the current UTC time and year, month, day. No inputs.",
            parameters=DatetimeArguments.model_json_schema(),
        ),
        current_time,
        arguments_model=DatetimeArguments,
    )
