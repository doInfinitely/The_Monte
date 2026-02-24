"""Protocol interfaces for pluggable infrastructure components.

All runtime dependencies (cache, browser, scraper) are coded against these
protocols so that concrete implementations can be swapped without changing
pipeline code.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Protocol


class Cache(Protocol):
    def get(self, key: str) -> Optional[Any]: ...
    def set(self, key: str, value: Any, ttl_seconds: int) -> None: ...
    def wrap(self, key: str, ttl_seconds: int, fn: Callable[[], Any]) -> Any:
        """Return cached value for *key*, or call *fn* and cache the result."""
        ...


class BrowserSession(Protocol):
    async def get(self, url: str) -> None: ...
    async def content(self) -> str: ...
    async def query_text(self, css: str) -> Optional[str]: ...
    async def query_attr(self, css: str, attr: str) -> Optional[str]: ...
    async def query_all_attrs(
        self, css: str, attr: str, limit: int = 50
    ) -> List[str]: ...
    async def close(self) -> None: ...


class Scraper(Protocol):
    async def search_sold(
        self,
        query: str,
        caps: Dict[str, int],
        cache: Cache,
        browser: BrowserSession,
    ) -> List[Dict[str, Any]]: ...
