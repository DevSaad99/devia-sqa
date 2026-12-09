"""Central bounded dispatch for public research tools."""

from dataclasses import dataclass
from typing import Protocol


class ToolUnavailable(Exception):
    """A configured research tool could not be reached or used."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    content: str
    published_at: str | None = None


@dataclass(frozen=True)
class ExtractedPage:
    url: str
    content: str


class SearchProvider(Protocol):
    async def search(
        self, query: str, region: str | None, language: str | None, limit: int
    ) -> list[SearchResult]: ...

    async def extract(self, urls: list[str]) -> list[ExtractedPage]: ...


@dataclass(frozen=True)
class RunBudget:
    max_searches: int
    max_pages: int


class ToolGateway:
    """Only gateway callers can dispatch registered public research adapters."""

    def __init__(self, provider: SearchProvider):
        self._provider = provider

    async def search(self, query: str, budget: RunBudget) -> list[SearchResult]:
        if budget.max_searches < 1:
            raise ValueError("Search budget exhausted")
        if not query.strip():
            raise ValueError("Search query is required")
        return await self._provider.search(query.strip(), None, None, budget.max_pages)

    async def extract(self, urls: list[str], budget: RunBudget) -> list[ExtractedPage]:
        selected = urls[: max(0, budget.max_pages)]
        if not selected:
            return []
        return await self._provider.extract(selected)
