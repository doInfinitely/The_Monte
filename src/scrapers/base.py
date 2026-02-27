"""Base scraper protocol for marketplace scrapers."""
from __future__ import annotations

from typing import Any, Dict, List, Protocol

from ..core.models import CompsRecord


class ScraperProtocol(Protocol):
    """Protocol that all marketplace scrapers must satisfy."""

    async def search_sold(
        self,
        query: str,
        caps: Dict[str, int],
        cache: Any,
        browser: Any,
    ) -> List[CompsRecord]: ...
