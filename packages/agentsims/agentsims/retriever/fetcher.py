"""
Web fetchers for the Adaptive Retrieval Engine.

Hierarchy:
  BaseWebFetcher      — abstract interface
  MockFetcher         — scripted results for testing (no network)
  DuckDuckGoFetcher   — free, no API key (uses ddgs)
  TavilyFetcher       — paid, LLM-optimized (uses Tavily HTTP API via httpx)
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

@dataclass
class FetchResult:
    title: str
    url: str
    snippet: str  # short summary / excerpt — what gets passed to the synthesizer

    def to_text(self) -> str:
        return f"[{self.title}] {self.snippet} ({self.url})"


# ---------------------------------------------------------------------------
# Base interface
# ---------------------------------------------------------------------------

class BaseWebFetcher(ABC):
    @abstractmethod
    async def search(self, query: str, top_k: int = 3) -> list[FetchResult]:
        """Return up to top_k results for the query. Fail silently — return [] on error."""
        ...

    async def search_many(self, queries: list[str], top_k: int = 3) -> list[FetchResult]:
        """Run multiple queries concurrently and deduplicate by URL."""
        tasks = [self.search(q, top_k=top_k) for q in queries]
        nested = await asyncio.gather(*tasks, return_exceptions=True)
        seen_urls: set[str] = set()
        results: list[FetchResult] = []
        for batch in nested:
            if isinstance(batch, Exception):
                continue
            for r in batch:
                if r.url not in seen_urls:
                    seen_urls.add(r.url)
                    results.append(r)
        return results


# ---------------------------------------------------------------------------
# MockFetcher — deterministic, no network, for testing
# ---------------------------------------------------------------------------

class MockFetcher(BaseWebFetcher):
    """
    Returns scripted results keyed by query substring match.
    Falls back to a generic result when no key matches.

    Usage:
        fetcher = MockFetcher(responses={
            "trade": [FetchResult("Reuters", "https://reuters.com", "US-China trade talks stall.")],
        })
    """

    def __init__(
        self,
        responses: dict[str, list[FetchResult]] | None = None,
        default_snippets: list[str] | None = None,
    ) -> None:
        self._responses = responses or {}
        self._defaults = default_snippets or [
            "Recent geopolitical developments show heightened tensions between the parties.",
            "Economic indicators suggest continued uncertainty in global markets.",
            "Diplomatic sources report ongoing back-channel negotiations.",
        ]

    async def search(self, query: str, top_k: int = 3) -> list[FetchResult]:
        q_lower = query.lower()
        for key, results in self._responses.items():
            if key.lower() in q_lower:
                return results[:top_k]
        # Generic fallback
        return [
            FetchResult(
                title=f"Search result for: {query}",
                url=f"https://mock.search/{query.replace(' ', '-')}",
                snippet=self._defaults[i % len(self._defaults)],
            )
            for i in range(min(top_k, len(self._defaults)))
        ]


# ---------------------------------------------------------------------------
# DuckDuckGoFetcher — free, no API key required
# ---------------------------------------------------------------------------

class DuckDuckGoFetcher(BaseWebFetcher):
    """
    Uses the `ddgs` library (pip install ddgs), formerly `duckduckgo_search`.
    Free, no API key needed. Rate-limited for high-volume use.
    """

    def __init__(self, timeout: int = 10) -> None:
        self._timeout = timeout
        self._ddgs: Any = None  # lazy import

    def _get_ddgs(self) -> Any:
        if self._ddgs is None:
            try:
                from ddgs import DDGS
                self._ddgs = DDGS()
            except ImportError as e:
                raise ImportError(
                    "ddgs is required for DuckDuckGoFetcher. "
                    "Install it with: pip install ddgs"
                ) from e
        return self._ddgs

    async def search(self, query: str, top_k: int = 3) -> list[FetchResult]:
        try:
            # ddgs is sync — run in thread to avoid blocking the event loop
            loop = asyncio.get_event_loop()
            results = await loop.run_in_executor(None, self._search_sync, query, top_k)
            return results
        except Exception:
            return []

    def _search_sync(self, query: str, top_k: int) -> list[FetchResult]:
        ddgs = self._get_ddgs()
        raw = ddgs.text(query, max_results=top_k)
        return [
            FetchResult(
                title=r.get("title", ""),
                url=r.get("href", ""),
                snippet=r.get("body", ""),
            )
            for r in (raw or [])
        ]


# ---------------------------------------------------------------------------
# TavilyFetcher — paid, LLM-optimized snippets
# ---------------------------------------------------------------------------

class TavilyFetcher(BaseWebFetcher):
    """
    Uses the Tavily Search API (https://tavily.com).
    Designed specifically for LLM use — returns clean, dense snippets.

    Requires: TAVILY_API_KEY env var or explicit api_key param.
    Install: pip install httpx (already a dependency)
    """

    ENDPOINT = "https://api.tavily.com/search"

    def __init__(self, api_key: str | None = None, timeout: int = 10) -> None:
        import os
        self._api_key = api_key or os.environ.get("TAVILY_API_KEY", "")
        self._timeout = timeout

    async def search(self, query: str, top_k: int = 3) -> list[FetchResult]:
        if not self._api_key:
            return []
        try:
            import httpx
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    self.ENDPOINT,
                    json={
                        "api_key": self._api_key,
                        "query": query,
                        "max_results": top_k,
                        "search_depth": "basic",
                        "include_answer": False,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            return [
                FetchResult(
                    title=r.get("title", ""),
                    url=r.get("url", ""),
                    snippet=r.get("content", ""),
                )
                for r in data.get("results", [])[:top_k]
            ]
        except Exception:
            return []
