"""Opt-in only: AGENT_RUN_LIVE=1 plus model credentials enables billable requests."""

import json
import os

import pytest
from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.client import OpenAICompatibleClient
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.builtin.datetime import datetime_tool
from agent_runtime.tools.registry import ToolRegistry


@pytest.mark.live
@pytest.mark.asyncio
@pytest.mark.skipif(os.environ.get("AGENT_RUN_LIVE") != "1", reason="Live model test is opt-in")
async def test_live_two_tools() -> None:
    key, model = os.environ.get("OPENAI_API_KEY"), os.environ.get("OPENAI_MODEL")
    if not key or not model:
        pytest.fail("Set OPENAI_API_KEY and OPENAI_MODEL for an explicitly requested live test")
    registry = ToolRegistry()
    registry.register(datetime_tool())
    registry.register(calculator_tool())
    async with AsyncOpenAI(
        api_key=key,
        base_url=os.environ.get("OPENAI_BASE_URL") or None,
        max_retries=0,
        timeout=30.0,
    ) as sdk:
        result = await AgentLoop(OpenAICompatibleClient(sdk, model), registry).run(
            "First call datetime to obtain the current UTC year. After receiving its result, "
            "call calculator to multiply that year by 12. Answer using the calculated value."
        )
    assert result.status == "completed", result.error_code
    batches = [[call.name for call in m.tool_calls] for m in result.messages if m.tool_calls]
    assert len(batches) >= 2
    assert "datetime" in batches[0]
    assert any("calculator" in batch for batch in batches[1:])
    assert result.final_answer

    calls = [call for message in result.messages for call in message.tool_calls]
    results = {
        message.tool_call_id: json.loads(message.content or "")
        for message in result.messages
        if message.role == "tool"
    }
    time_call = next(call for call in calls if call.name == "datetime")
    assert results[time_call.call_id]["ok"]
    year = json.loads(results[time_call.call_id]["content"])["year"]
    calc_calls = [call for call in calls if call.name == "calculator"]
    assert any(
        json.loads(call.arguments_json) == {"operation": "multiply", "a": year, "b": 12}
        for call in calc_calls
    )
    assert any(
        results[call.call_id]["ok"]
        and json.loads(results[call.call_id]["content"])["result"] == year * 12
        for call in calc_calls
    )
    assert str(year * 12) in result.final_answer.replace(",", "")
