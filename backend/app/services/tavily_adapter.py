"""Tavily Search and Extract adapter using the documented HTTP API."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.settings import settings
from app.services.tool_gateway import ExtractedPage, SearchResult, ToolUnavailable


def canonical_public_url(value: str) -> str:
    """Normalize and reject URLs that are not public HTTP(S) destinations."""
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError
        if parsed.username or parsed.password:
            raise ValueError
        host = parsed.hostname.rstrip(".").lower()
        if re.fullmatch(r"(?:0x[0-9a-f]+|[0-9.]+)", host):
            raise ValueError
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError
        port = parsed.port
        if port not in (None, 80, 443):
            raise ValueError
        host_display = f"[{host}]" if ":" in host else host
        netloc = (
            host_display
            if port is None
            or (parsed.scheme == "http" and port == 80)
            or (parsed.scheme == "https" and port == 443)
            else f"{host_display}:{port}"
        )
        path = parsed.path.rstrip("/") or "/"
        return urlunsplit((parsed.scheme.lower(), netloc, path, "", ""))
    except (TypeError, ValueError) as error:
        raise ValueError("Source URL must be a public HTTP or HTTPS address") from error


class TavilyAdapter:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        base_url: str = "https://api.tavily.com",
        resolver: Callable[[str, int], Awaitable[list[str]]] | None = None,
    ):
        self._api_key = (
            api_key
            if api_key is not None
            else settings.tavily_api_key.get_secret_value()
        )
        self._timeout = (
            timeout if timeout is not None else settings.research_timeout_seconds
        )
        self._transport = transport
        self._base_url = base_url.rstrip("/")
        self._resolver = resolver or self._resolve_host

    @staticmethod
    async def _resolve_host(host: str, port: int) -> list[str]:
        loop = asyncio.get_running_loop()
        records = await asyncio.wait_for(
            loop.getaddrinfo(host, port, type=socket.SOCK_STREAM), timeout=3
        )
        return list({record[4][0] for record in records})

    async def _validate_resolved_host(self, url: str) -> None:
        parsed = urlsplit(url)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            addresses = await self._resolver(parsed.hostname or "", port)
            if not addresses or any(
                not ipaddress.ip_address(address).is_global for address in addresses
            ):
                raise ValueError
        except (OSError, TimeoutError, ValueError) as error:
            raise ToolUnavailable(
                "Source host did not resolve to a public address"
            ) from error

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(self._timeout),
            transport=self._transport,
            follow_redirects=False,
            headers={"Authorization": f"Bearer {self._api_key}"},
        )

    async def search(
        self, query: str, region: str | None, language: str | None, limit: int
    ) -> list[SearchResult]:
        if not self._api_key:
            raise ToolUnavailable("Search provider is not configured")
        try:
            async with self._client() as client:
                response = await client.post(
                    "/search",
                    json={
                        "query": query,
                        "max_results": min(max(limit, 1), 20),
                        "topic": "general",
                        "include_published_date": True,
                    },
                )
                response.raise_for_status()
                raw_results = response.json().get("results", [])
            results = []
            for item in raw_results:
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    continue
                canonical_public_url(item["url"])
                await self._validate_resolved_host(item["url"])
                results.append(
                    SearchResult(
                        title=str(item.get("title") or "")[:1000],
                        url=item["url"],
                        content=str(
                            item.get("content") or item.get("raw_content") or ""
                        )[:20000],
                        published_at=item.get("published_date")
                        if isinstance(item.get("published_date"), str)
                        else None,
                    )
                )
            return results
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ToolUnavailable(
                "Search provider returned an unavailable or invalid response"
            ) from error

    async def extract(self, urls: list[str]) -> list[ExtractedPage]:
        if not self._api_key:
            raise ToolUnavailable("Search provider is not configured")
        safe_urls = []
        for url in dict.fromkeys(urls):
            canonical_public_url(url)
            await self._validate_resolved_host(url)
            safe_urls.append(url)
        if not safe_urls:
            return []
        try:
            async with self._client() as client:
                response = await client.post(
                    "/extract", json={"urls": safe_urls[:20], "extract_depth": "basic"}
                )
                response.raise_for_status()
                raw_results = response.json().get("results", [])
            pages = []
            for item in raw_results:
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    continue
                canonical_public_url(item["url"])
                await self._validate_resolved_host(item["url"])
                pages.append(
                    ExtractedPage(
                        url=item["url"],
                        content=str(item.get("raw_content") or "")[:100000],
                    )
                )
            return pages
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ToolUnavailable(
                "Extraction provider returned an unavailable or invalid response"
            ) from error
