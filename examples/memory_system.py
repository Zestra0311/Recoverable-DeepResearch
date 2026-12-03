"""Offline protocol demo. Pass --live for real-model extraction and answers."""

import argparse
import asyncio
import json
import os
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from openai import AsyncOpenAI

from agent_runtime.core.agent_loop import AgentLoop
from agent_runtime.llm.client import LLMClient, OpenAICompatibleClient
from agent_runtime.llm.models import Message
from agent_runtime.memory.extractor import LLMMemoryExtractor
from agent_runtime.memory.manager import MemoryManager
from agent_runtime.memory.models import MemoryCandidate
from agent_runtime.memory.store import MemoryStore
from agent_runtime.session.manager import SessionManager
from agent_runtime.session.repository import SessionRepository
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import ToolDefinition


class OfflineClient:
    """Scripted responses verify plumbing, not model reasoning."""

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> Message:
        if "Extract durable" in (messages[0].content or ""):
            sources: dict[str, str] = json.loads(messages[-1].content or "{}")
            event, text = next(iter(sources.items()))
            item = MemoryCandidate(
                category="preference",
                key="coding.language",
                content="Prefer Python for coding",
                importance=0.9,
                durable=True,
                source_event_id=event,
                evidence=text,
            )
            return Message(
                role="assistant", content=json.dumps({"candidates": [item.model_dump()]})
            )
        recalled = any("Prefer Python for coding" in (m.content or "") for m in messages[1:-1])
        return Message(
            role="assistant", content=f"Offline demo: recalled Python preference={recalled}"
        )


async def demo(client: LLMClient) -> None:
    with TemporaryDirectory() as directory:
        repo = SessionRepository(Path(directory) / "sessions.sqlite")
        store = MemoryStore(Path(directory) / "memory.sqlite")
        try:
            memory = MemoryManager(store, LLMMemoryExtractor(client))
            manager = SessionManager(repo, AgentLoop(client, ToolRegistry()), memory=memory)
            first, second = repo.create("alice"), repo.create("alice")
            await manager.run(first.session_id, "alice", "Prefer Python for coding")
            result = await memory.learn(repo, first.session_id, "alice")
            print(f"Stored={len(result.stored)}, rejected={result.rejected}")
            answer = await manager.run(second.session_id, "alice", "What is my coding language?")
            print(answer.final_answer)
            if result.stored:
                old = result.stored[0]
                revised = MemoryCandidate.model_validate(
                    {
                        **old.model_dump(include=set(MemoryCandidate.model_fields)),
                        "content": "Prefer Rust for coding",
                        "evidence": "Host correction: Prefer Rust for coding",
                    }
                )
                new = store.update(
                    "alice",
                    old.key,
                    revised,
                    expected_version=old.version,
                    expected_memory_id=old.memory_id,
                    session_id=second.session_id,
                )
                print(f"Updated version={new.version}: {new.content}")
                store.delete(
                    "alice", new.key, expected_version=new.version, expected_memory_id=new.memory_id
                )
                print(f"After deletion: {len(store.list('alice'))} memories")
        finally:
            store.close()
            repo.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        model = os.environ.get("OPENAI_MODEL")
        if not model or not os.environ.get("OPENAI_API_KEY"):
            parser.error("--live requires OPENAI_MODEL and OPENAI_API_KEY")
        async with AsyncOpenAI() as sdk:
            await demo(OpenAICompatibleClient(sdk, model))
    else:
        await demo(OfflineClient())


if __name__ == "__main__":
    asyncio.run(main())
