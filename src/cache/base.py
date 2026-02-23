from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Protocol


class CacheStats:
    """Accumulated hit/miss counters keyed by cache-key namespace."""

    __slots__ = ("hits", "misses")

    def __init__(self) -> None:
        self.hits: Dict[str, int] = {}
        self.misses: Dict[str, int] = {}

    def record_hit(self, namespace: str) -> None:
        self.hits[namespace] = self.hits.get(namespace, 0) + 1

    def record_miss(self, namespace: str) -> None:
        self.misses[namespace] = self.misses.get(namespace, 0) + 1

    def snapshot(self) -> Dict[str, Dict[str, int]]:
        return {"hits": dict(self.hits), "misses": dict(self.misses)}


class Cache(Protocol):
    """Protocol every cache backend must satisfy.

    Matches the core ``Cache`` protocol in ``src/core/interfaces.py``
    plus additional lifecycle helpers.
    """

    def get(self, key: str) -> Optional[Any]: ...
    def set(self, key: str, value: Any, ttl_seconds: int) -> None: ...
    def wrap(self, key: str, ttl_seconds: int, fn: Callable[[], Any]) -> Any: ...
    def delete(self, key: str) -> bool: ...
    def clear(self) -> int: ...
    @property
    def stats(self) -> CacheStats: ...
