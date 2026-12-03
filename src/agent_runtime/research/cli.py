"""Research CLI. Offline by default; --live explicitly enables paid API requests."""

import argparse
import asyncio
import os
from pathlib import Path

import httpx
from openai import AsyncOpenAI

from agent_runtime.applications.research_agent import ResearchAgent
from agent_runtime.llm.client import LLMClient, OpenAICompatibleClient
from agent_runtime.research.fetch import Fetcher, WebFetcher
from agent_runtime.research.offline import OfflineClient, OfflineFetcher, OfflineSearch
from agent_runtime.research.search import BraveSearch, SearchProvider


async def execute(
    args: argparse.Namespace, client: LLMClient, search: SearchProvider, fetcher: Fetcher
) -> int:
    app = ResearchAgent(
        args.data,
        client,
        search,
        fetcher,
        document_root=args.documents,
        profile="live" if args.live else "offline",
    )
    try:
        if args.history:
            for item in app.history(args.user):
                print(item.model_dump_json())
            return 0
        if args.export:
            print(app.markdown(args.export, args.user))
            return 0
        run = (
            app.get(args.resume, args.user)
            if args.resume
            else await app.create(args.question, args.user)
        )
        print(f"run_id={run.run_id}", flush=True)
        run = await app.run(
            run.run_id,
            args.user,
            interrupt_after=args.interrupt_after,
            retry_failed=args.retry_failed,
            abandoned_owner=args.abandoned_owner,
        )
        print(run.model_dump_json())
        if run.report is not None:
            print(app.markdown(run.run_id, args.user))
        return 0 if run.status in {"COMPLETED", "INTERRUPTED"} else 1
    finally:
        app.close()


async def async_main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default="How does durable agent recovery work?")
    parser.add_argument("--data", type=Path, default=Path("data/research-offline"))
    parser.add_argument("--user", default="local-user")
    parser.add_argument("--documents", type=Path)
    parser.add_argument("--live", action="store_true")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--resume")
    action.add_argument("--history", action="store_true")
    action.add_argument("--export", metavar="RUN_ID")
    parser.add_argument("--interrupt-after")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--abandoned-owner")
    args = parser.parse_args()
    if not args.live or args.history or args.export:
        if not args.history and not args.export:
            print("OFFLINE: fixed recovery fixture; arbitrary question quality is not evaluated.")
        return await execute(args, OfflineClient(), OfflineSearch(), OfflineFetcher())
    async with (
        AsyncOpenAI(timeout=30, max_retries=0) as sdk,
        httpx.AsyncClient(trust_env=False) as http,
    ):
        return await execute(
            args,
            OpenAICompatibleClient(sdk, os.environ["OPENAI_MODEL"]),
            BraveSearch(http, os.environ["BRAVE_SEARCH_API_KEY"]),
            WebFetcher(),
        )


def main() -> None:
    try:
        code = asyncio.run(async_main())
    except (ValueError, KeyError, OSError) as exc:
        # Avoid dumping request objects or credentials in CLI failures.
        print(f"Research failed: {type(exc).__name__}")
        code = 2
    raise SystemExit(code)


if __name__ == "__main__":
    main()
