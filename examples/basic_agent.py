"""Run with --offline for a scripted demonstration, or configure a real model."""

import argparse
import asyncio
import json
import os
from collections.abc import Sequence

from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.core.state import RunResult
from agent_runtime.llm.client import OpenAICompatibleClient
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.builtin.datetime import datetime_tool
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolDefinition

DEFAULT_PROMPT = (
    "First call datetime to get the current UTC year. "
    "Then call calculator to multiply that year by 12. Answer using the results."
)


class ScriptedDemoClient:
    """Offline teaching fixture, not a language model and not a live-model acceptance test."""

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        results = [message for message in messages if message.role == "tool"]
        if not results:
            call = ToolCall(call_id="time-1", name="datetime", arguments_json="{}")
        elif len(results) == 1:
            envelope = json.loads(results[-1].content or "")
            year = json.loads(envelope["content"])["year"]
            call = ToolCall(
                call_id="calc-1",
                name="calculator",
                arguments_json=json.dumps({"operation": "multiply", "a": year, "b": 12}),
            )
        else:
            year = json.loads(json.loads(results[0].content or "")["content"])["year"]
            value = json.loads(json.loads(results[1].content or "")["content"])["result"]
            return Message(
                role="assistant", content=f"UTC year {year} multiplied by 12 is {value:g}."
            )
        return Message(role="assistant", tool_calls=(call,))


async def run_example(offline: bool, prompt: str, max_steps: int) -> RunResult:
    registry = ToolRegistry()
    registry.register(datetime_tool())
    registry.register(calculator_tool())
    if offline:
        return await AgentLoop(ScriptedDemoClient(), registry, max_steps=max_steps).run(prompt)
    key = os.environ.get("OPENAI_API_KEY", "")
    model = os.environ.get("OPENAI_MODEL", "")
    if not key.strip() or not model.strip():
        raise ValueError("Set OPENAI_API_KEY and OPENAI_MODEL, or use --offline")
    async with AsyncOpenAI(
        api_key=key,
        base_url=os.environ.get("OPENAI_BASE_URL") or None,
        max_retries=0,
        timeout=30.0,
    ) as sdk:
        return await AgentLoop(
            OpenAICompatibleClient(sdk, model), registry, max_steps=max_steps
        ).run(prompt)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline", action="store_true", help="Scripted two-tool demo; no model call"
    )
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument(
        "--trace", action="store_true", help="Print this run's messages (may be private)"
    )
    args = parser.parse_args()
    if args.offline and args.prompt != DEFAULT_PROMPT:
        parser.error("--offline supports only the fixed demo question")
    try:
        result = asyncio.run(run_example(args.offline, args.prompt, args.max_steps))
    except ValueError:
        parser.exit(
            2,
            "Invalid configuration: use positive --max-steps and configure "
            "OPENAI_API_KEY/OPENAI_MODEL, or use --offline.\n",
        )
    print(
        f"mode={'scripted-offline' if args.offline else 'live-model'} status={result.status} "
        f"model_calls={result.model_calls}"
    )
    if args.trace:
        for message in result.messages:
            print(message.model_dump_json())
    if result.final_answer:
        print(result.final_answer)
    elif result.error_code:
        print(result.error_code)
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
