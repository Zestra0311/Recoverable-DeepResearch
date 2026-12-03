"""Run-scoped research tools; identities and access roots belong to the host."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from agent_runtime.research.fetch import Fetcher, canonical_url
from agent_runtime.research.reader import extract, read_local
from agent_runtime.research.search import SearchProvider
from agent_runtime.research.store import SourceStore
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.schemas import (
    ExecutionPolicy,
    RegisteredTool,
    ToolCategory,
    ToolDefinition,
)


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchArgs(Arguments):
    query: str = Field(min_length=1, max_length=600)
    count: int = Field(default=5, ge=1, le=10)


class FetchArgs(Arguments):
    url: str = Field(min_length=1, max_length=4096)


class DocumentArgs(Arguments):
    path: str = Field(min_length=1, max_length=1000)


class ReadArgs(Arguments):
    source_id: str
    offset: int = Field(default=0, ge=0)


class ResearchTools:
    def __init__(
        self,
        store: SourceStore,
        run_id: str,
        user_id: str,
        search: SearchProvider,
        fetcher: Fetcher,
        document_root: Path | None,
    ) -> None:
        self.store, self.run_id, self.user_id = store, run_id, user_id
        self.search, self.fetcher, self.document_root = search, fetcher, document_root

    def registry(self) -> ToolRegistry:
        registry = ToolRegistry()

        def add(
            name: str,
            description: str,
            model: type[BaseModel],
            handler: Callable[[dict[str, object]], Awaitable[str]],
            category: ToolCategory,
        ) -> None:
            registry.register(
                RegisteredTool(
                    ToolDefinition(name=name, description=description, parameters={}),
                    handler,
                    arguments_model=model,
                    category=category,
                    policy=ExecutionPolicy(timeout_seconds=50, retry_safe=True),
                )
            )

        add(
            "search",
            "Search web; snippets are discovery hints, not citable evidence.",
            SearchArgs,
            self.search_tool,
            ToolCategory.SEARCH,
        )
        add(
            "fetch",
            "Acquire a URL snapshot. Then use read_source for citable evidence.",
            FetchArgs,
            self.fetch_tool,
            ToolCategory.WEB_FETCH,
        )
        add(
            "read_source",
            "Read up to 3 evidence chunks at offset; continue using next_offset.",
            ReadArgs,
            self.read_tool,
            ToolCategory.DOCUMENT_READ,
        )
        if self.document_root is not None:
            add(
                "read_document",
                "Acquire txt/md/pdf relative to the host document root.",
                DocumentArgs,
                self.document_tool,
                ToolCategory.DOCUMENT_READ,
            )
        return registry

    async def search_tool(self, raw: dict[str, object]) -> str:
        args = SearchArgs.model_validate(raw)
        results = await self.search.search(args.query, args.count)
        return json.dumps([r.model_dump() for r in results], ensure_ascii=False)

    def capacity(self) -> None:
        if len(self.store.list(self.run_id, self.user_id)) >= 40:
            raise ValueError("Research source budget exhausted")

    async def fetch_tool(self, raw: dict[str, object]) -> str:
        uri = canonical_url(FetchArgs.model_validate(raw).url)
        source = self.store.find(self.run_id, self.user_id, uri)
        if source is None:
            self.capacity()
            fetched = await self.fetcher.fetch(uri)
            source = await asyncio.to_thread(extract, fetched.data, fetched.media_type, fetched.url)
            source = self.store.put(self.run_id, self.user_id, uri, source)
        return json.dumps(
            {"source_id": source.source_id, "uri": source.uri, "chunks": len(source.evidence)}
        )

    async def document_tool(self, raw: dict[str, object]) -> str:
        if self.document_root is None:
            raise ValueError("No document root configured")
        relative = DocumentArgs.model_validate(raw).path
        # Reading is root-checked on every execution, even when an old source exists.
        root = self.document_root.resolve(strict=True)
        target = (root / relative).resolve(strict=True)
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError("Document outside configured root")
        source = self.store.find(self.run_id, self.user_id, target.as_uri())
        if source is None:
            self.capacity()
            source = await asyncio.to_thread(read_local, root, relative)
            source = self.store.put(self.run_id, self.user_id, source.uri, source)
        return json.dumps({"source_id": source.source_id, "chunks": len(source.evidence)})

    async def read_tool(self, raw: dict[str, object]) -> str:
        args = ReadArgs.model_validate(raw)
        source = next(
            (
                s
                for s in self.store.list(self.run_id, self.user_id)
                if s.source_id == args.source_id
            ),
            None,
        )
        if source is None or args.offset >= len(source.evidence):
            raise ValueError("Unknown source or invalid offset")
        chunks = source.evidence[args.offset : args.offset + 3]
        self.store.mark_read(self.run_id, self.user_id, tuple(e.evidence_id for e in chunks))
        return json.dumps(
            {
                "evidence": [e.model_dump() for e in chunks],
                "next_offset": args.offset + 3 if args.offset + 3 < len(source.evidence) else None,
            },
            ensure_ascii=False,
        )
