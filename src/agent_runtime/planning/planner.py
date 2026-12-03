"""Bounded model planning; model output grants no tool authority."""

import asyncio
import math

from agent_runtime.llm.client import LLMClient, traced_complete
from agent_runtime.llm.models import Message
from agent_runtime.planning.task import Plan


class TaskPlanner:
    def __init__(self, client: LLMClient, *, timeout: float = 30.0) -> None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.client = client
        self.timeout = timeout

    async def plan(self, objective: str) -> Plan:
        if not objective.strip() or len(objective) > 8000 or len(objective.encode()) > 16000:
            raise ValueError("Objective is empty or too large")
        async with asyncio.timeout(self.timeout) as deadline:
            reply = await traced_complete(
                self.client,
                (
                    Message(
                        role="system",
                        content=(
                            "Decompose the goal into a small dependency DAG, ending in synthesis. "
                            "Return only JSON: {objective: string, tasks: [{task_id: string, "
                            "instruction: string, dependencies: [task_id]}]}. "
                            "Use at most 64 tasks. Do not execute tools."
                        ),
                    ),
                    Message(role="user", content=objective),
                ),
                (),
            )
        if deadline.expired():
            raise TimeoutError("Planner timed out")
        if reply.role != "assistant" or reply.tool_calls or not reply.content:
            raise ValueError("Expected a JSON plan")
        if len(reply.content.encode()) > 128000:
            raise ValueError("Plan exceeds output limit")
        plan = Plan.model_validate_json(reply.content)
        # Keep the host's goal authoritative, regardless of the model paraphrase.
        return Plan(objective=objective, tasks=plan.tasks)
