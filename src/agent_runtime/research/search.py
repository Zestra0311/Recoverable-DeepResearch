"""Replaceable search provider; only the explicit live adapter uses the network."""

import json
from typing import Protocol

import httpx

from agent_runtime.research.fetch import canonical_url
from agent_runtime.research.models import SearchResult


class SearchProvider(Protocol):
    async def search(self, query: str, count: int = 5) -> tuple[SearchResult, ...]: ...


class BraveSearch:
    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        if not api_key.strip():
            raise ValueError("Brave API key required")
        self.client, self.api_key = client, api_key

    async def search(self, query: str, count: int = 5) -> tuple[SearchResult, ...]:
        if not query.strip() or len(query) > 600 or len(query.split()) > 75 or not 1 <= count <= 10:
            raise ValueError("Search query or count outside limits")
        async with self.client.stream(
            "GET",
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "count": count},
            headers={"X-Subscription-Token": self.api_key},
            timeout=20,
            follow_redirects=False,
        ) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > 1_000_000:
                    raise ValueError("Search response exceeds byte limit")
        payload = json.loads(body)
        results: list[SearchResult] = []
        seen: set[str] = set()
        for item in payload.get("web", {}).get("results", []):
            url = canonical_url(item["url"])
            if url not in seen:
                seen.add(url)
                results.append(
                    SearchResult(
                        title=item["title"][:1000],
                        url=url,
                        snippet=item.get("description", "")[:4000],
                    )
                )
            if len(results) == count:
                break
        return tuple(results)
