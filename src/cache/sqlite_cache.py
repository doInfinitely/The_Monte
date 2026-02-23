from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Callable, Optional

from .base import CacheStats
from .keys import namespace_of

_MISSING = object()


class SQLiteCache:
    """SQLite-backed cache with TTL expiry and per-namespace hit/miss counters.

    Example usage::

        cache = SQLiteCache(":memory:")
        cache.set("q2comps:ebay:v1:abc123", [{"id": 1}], ttl_seconds=86400)
        result = cache.get("q2comps:ebay:v1:abc123")
        print(cache.stats.snapshot())
    """

    def __init__(self, path: str = "cache.sqlite3") -> None:
        self.path = path
        self._stats = CacheStats()
        self._con = sqlite3.connect(path)
        self._init_db()

    def _init_db(self) -> None:
        self._con.execute(
            """
            CREATE TABLE IF NOT EXISTS cache (
              key   TEXT PRIMARY KEY,
              value TEXT NOT NULL,
              expires_at REAL NOT NULL
            )
            """
        )
        self._con.execute(
            "CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache(expires_at)"
        )
        self._con.commit()

    def _record_hit(self, key: str) -> None:
        self._stats.record_hit(namespace_of(key))

    def _record_miss(self, key: str) -> None:
        self._stats.record_miss(namespace_of(key))

    def _raw_get(self, key: str) -> Any:
        """Return cached value or ``_MISSING`` sentinel.  Records hit/miss."""
        now = time.time()
        row = self._con.execute(
            "SELECT value, expires_at FROM cache WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            self._record_miss(key)
            return _MISSING
        value_s, expires_at = row
        if expires_at < now:
            self._con.execute("DELETE FROM cache WHERE key = ?", (key,))
            self._con.commit()
            self._record_miss(key)
            return _MISSING
        self._record_hit(key)
        return json.loads(value_s)

    def get(self, key: str) -> Optional[Any]:
        result = self._raw_get(key)
        return None if result is _MISSING else result

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        expires_at = time.time() + ttl_seconds
        self._con.execute(
            "INSERT OR REPLACE INTO cache(key, value, expires_at) VALUES (?, ?, ?)",
            (key, json.dumps(value, ensure_ascii=False), expires_at),
        )
        self._con.commit()

    def wrap(self, key: str, ttl_seconds: int, fn: Callable[[], Any]) -> Any:
        """Return cached value for *key*, or call *fn* and cache the result.

        Unlike ``get()``, this correctly handles ``None`` as a cached value.
        """
        cached = self._raw_get(key)
        if cached is not _MISSING:
            return cached
        value = fn()
        self.set(key, value, ttl_seconds)
        return value

    def delete(self, key: str) -> bool:
        """Remove a key. Returns True if the key existed."""
        cur = self._con.execute("DELETE FROM cache WHERE key = ?", (key,))
        self._con.commit()
        return cur.rowcount > 0

    def evict_expired(self) -> int:
        """Bulk-remove expired entries. Returns count removed."""
        cur = self._con.execute(
            "DELETE FROM cache WHERE expires_at < ?", (time.time(),)
        )
        self._con.commit()
        return cur.rowcount

    @property
    def stats(self) -> CacheStats:
        return self._stats

    def clear(self) -> int:
        """Delete **all** cached entries.  Returns the number of rows removed."""
        cur = self._con.execute("DELETE FROM cache")
        self._con.commit()
        return cur.rowcount

    def size(self) -> int:
        """Return total number of non-expired entries currently in cache."""
        now = time.time()
        row = self._con.execute(
            "SELECT COUNT(*) FROM cache WHERE expires_at >= ?", (now,)
        ).fetchone()
        return row[0] if row else 0

    def close(self) -> None:
        """Close the underlying database connection."""
        self._con.close()

    def __enter__(self) -> SQLiteCache:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
