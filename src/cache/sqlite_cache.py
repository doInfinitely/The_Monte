from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Callable, Optional


class SQLiteCache:
    def __init__(self, path: str = "cache.sqlite3"):
        self.path = path
        self._init_db()

    def _init_db(self) -> None:
        con = sqlite3.connect(self.path)
        try:
            con.execute(
                '''
                CREATE TABLE IF NOT EXISTS cache (
                  key TEXT PRIMARY KEY,
                  value TEXT NOT NULL,
                  expires_at REAL NOT NULL
                )
                '''
            )
            con.commit()
        finally:
            con.close()

    def get(self, key: str) -> Optional[Any]:
        now = time.time()
        con = sqlite3.connect(self.path)
        try:
            row = con.execute("SELECT value, expires_at FROM cache WHERE key = ?", (key,)).fetchone()
            if not row:
                return None
            value_s, expires_at = row
            if expires_at < now:
                con.execute("DELETE FROM cache WHERE key = ?", (key,))
                con.commit()
                return None
            return json.loads(value_s)
        finally:
            con.close()

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        expires_at = time.time() + ttl_seconds
        con = sqlite3.connect(self.path)
        try:
            con.execute(
                "INSERT OR REPLACE INTO cache(key, value, expires_at) VALUES (?, ?, ?)",
                (key, json.dumps(value, ensure_ascii=False), expires_at),
            )
            con.commit()
        finally:
            con.close()

    def wrap(self, key: str, ttl_seconds: int, fn: Callable[[], Any]) -> Any:
        v = self.get(key)
        if v is not None:
            return v
        v = fn()
        self.set(key, v, ttl_seconds)
        return v
