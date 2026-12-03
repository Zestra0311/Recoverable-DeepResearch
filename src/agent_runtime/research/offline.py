"""Explicit deterministic fixtures. These do not measure real research quality."""

import json
from collections.abc import Sequence

from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.research.fetch import Fetched
from agent_runtime.research.models import SearchResult
from agent_runtime.tools.schemas import ToolDefinition

URL = "https://research.example/runtime"
BODY = (
    b"A checkpoint records completed tasks and confirmed tool results.\n"
    b"Recovery reuses confirmed results."
)


class OfflineSearch:
    async def search(self, query: str, count: int = 5) -> tuple[SearchResult, ...]:
        return (SearchResult(title="Offline runtime fixture", url=URL, snippet="Recovery example"),)


class OfflineFetcher:
    def __init__(self) -> None:
        self.calls = 0

    async def fetch(self, url: str) -> Fetched:
        self.calls += 1
        if url != URL:
            raise ValueError("URL not in offline fixture")
        return Fetched(url, "text/plain", BODY)


class OfflineClient:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        self.calls += 1
        if not tools:
            return Message(
                role="assistant",
                content=json.dumps(
                    {
                        "objective": "Offline research",
                        "tasks": [
                            {
                                "task_id": "gather",
                                "instruction": "Search, fetch and read evidence",
                                "dependencies": [],
                            },
                            {
                                "task_id": "analyze",
                                "instruction": "Analyze evidence",
                                "dependencies": ["gather"],
                            },
                        ],
                    }
                ),
            )
        user = next(m for m in reversed(messages) if m.role == "user")
        task = json.loads(user.content or "{}")
        instruction = task["task"]
        if "Synthesize" in instruction:
            if task["dependency_results"]["gather"] == "Evidence unavailable":
                return Message(
                    role="assistant",
                    content=json.dumps(
                        {
                            "title": "Evidence unavailable",
                            "claims": [],
                            "limitations": ["Fetch failed"],
                        }
                    ),
                )
            evidence = json.loads(task["dependency_results"]["gather"])
            return Message(
                role="assistant",
                content=json.dumps(
                    {
                        "title": "Offline research: durable recovery",
                        "claims": [
                            {
                                "text": "Confirmed results can be reused after interruption.",
                                "evidence_ids": [evidence["evidence_id"]],
                            }
                        ],
                        "limitations": [
                            "Deterministic fixture, not real model or web quality validation."
                        ],
                    }
                ),
            )
        if "Analyze" in instruction:
            return Message(role="assistant", content=task["dependency_results"]["gather"])
        results = [json.loads(m.content or "{}") for m in messages if m.role == "tool"]
        if any(not result["ok"] for result in results):
            return Message(role="assistant", content="Evidence unavailable")
        if len(results) == 0:
            name, args = "search", {"query": "durable recovery"}
        elif len(results) == 1:
            name, args = "fetch", {"url": URL}
        elif len(results) == 2:
            source = json.loads(results[-1]["content"])
            name, args = "read_source", {"source_id": source["source_id"]}
        else:
            evidence = json.loads(results[-1]["content"])["evidence"][0]
            return Message(role="assistant", content=json.dumps(evidence))
        return Message(
            role="assistant",
            tool_calls=(
                ToolCall(
                    call_id=f"offline-{len(results)}", name=name, arguments_json=json.dumps(args)
                ),
            ),
        )
