"""Opt-in telemetry demo. --live sends a real provider request."""

import argparse
import asyncio
import json
import os
from dataclasses import asdict
from pathlib import Path

from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.evaluation.cases import ScriptedClient, call
from agent_runtime.llm.client import LLMClient, OpenAICompatibleClient
from agent_runtime.llm.models import Message
from agent_runtime.observability.logger import JsonlSink
from agent_runtime.observability.metrics import summarize
from agent_runtime.observability.tracer import Tracer
from agent_runtime.tools.builtin.calculator import calculator_tool
from agent_runtime.tools.registry import ToolRegistry


async def run(client: LLMClient, output: Path) -> None:
    registry = ToolRegistry()
    registry.register(calculator_tool())
    tracer = Tracer(JsonlSink(output))
    with tracer.trace(task_id="demo"):
        result = await AgentLoop(client, registry).run("Use calculator to add 2 and 3.")
    print(json.dumps({"status": result.status, "metrics": asdict(summarize(tracer.events))}))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("data/demo-trace.jsonl"))
    args = parser.parse_args()
    if args.live:
        async with AsyncOpenAI(
            api_key=os.environ["OPENAI_API_KEY"], base_url=os.environ.get("OPENAI_BASE_URL")
        ) as sdk:
            await run(OpenAICompatibleClient(sdk, os.environ["OPENAI_MODEL"]), args.output)
    else:
        await run(
            ScriptedClient([call("sum", 2, 3), Message(role="assistant", content="5")]), args.output
        )


if __name__ == "__main__":
    asyncio.run(main())
