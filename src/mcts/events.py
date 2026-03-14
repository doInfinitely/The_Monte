"""Append-only event store for MCTS replay and dashboards (SQLite-backed)."""
from __future__ import annotations

import json
import sqlite3
import time
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class EventType(str, Enum):
    SELECT_PATH = "SELECT_PATH"
    APPLY_VL = "APPLY_VL"
    RELEASE_VL = "RELEASE_VL"
    LOCK_ATTEMPT = "LOCK_ATTEMPT"
    EVAL_START = "EVAL_START"
    EVAL_END = "EVAL_END"
    BACKPROP_DONE = "BACKPROP_DONE"
    EXPAND = "EXPAND"
    PARAM_CHANGE = "PARAM_CHANGE"


@dataclass
class MCTSEvent:
    t: float
    worker_id: str
    event_type: str
    node_id: str
    path: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)


class EventStore:
    """SQLite-backed append-only event store with periodic snapshots."""

    def __init__(self, db_path: str = "mcts_events.db") -> None:
        self.db_path = db_path
        self._local = threading.local()
        self._init_db()

    @property
    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path, timeout=30)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA busy_timeout=30000")
        return self._local.conn

    def _init_db(self) -> None:
        conn = self._conn
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                t REAL NOT NULL,
                worker_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                node_id TEXT NOT NULL,
                path TEXT NOT NULL DEFAULT '[]',
                meta TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS node_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                t REAL NOT NULL,
                data TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS worker_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                t REAL NOT NULL,
                data TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_events_t ON events(t);
            CREATE INDEX IF NOT EXISTS idx_node_snap_t ON node_snapshots(t);
            CREATE INDEX IF NOT EXISTS idx_worker_snap_t ON worker_snapshots(t);
        """)
        conn.commit()

    # -- write -------------------------------------------------------------

    def log_event(
        self,
        worker_id: str,
        event_type: str,
        node_id: str,
        path: Optional[List[str]] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        t = time.time()
        self._conn.execute(
            "INSERT INTO events (t, worker_id, event_type, node_id, path, meta) VALUES (?,?,?,?,?,?)",
            (t, worker_id, event_type, node_id, json.dumps(path or []), json.dumps(meta or {})),
        )
        self._conn.commit()

    def log_node_snapshot(self, data: Dict[str, Any]) -> None:
        t = time.time()
        self._conn.execute(
            "INSERT INTO node_snapshots (t, data) VALUES (?,?)",
            (t, json.dumps(data)),
        )
        self._conn.commit()

    def log_worker_snapshot(self, data: List[Dict[str, Any]]) -> None:
        t = time.time()
        self._conn.execute(
            "INSERT INTO worker_snapshots (t, data) VALUES (?,?)",
            (t, json.dumps(data)),
        )
        self._conn.commit()

    # -- read --------------------------------------------------------------

    def get_events(
        self,
        since_t: float = 0.0,
        until_t: Optional[float] = None,
    ) -> List[MCTSEvent]:
        if until_t is None:
            until_t = time.time() + 1
        rows = self._conn.execute(
            "SELECT t, worker_id, event_type, node_id, path, meta FROM events WHERE t >= ? AND t <= ? ORDER BY t",
            (since_t, until_t),
        ).fetchall()
        return [
            MCTSEvent(
                t=r["t"],
                worker_id=r["worker_id"],
                event_type=r["event_type"],
                node_id=r["node_id"],
                path=json.loads(r["path"]),
                meta=json.loads(r["meta"]),
            )
            for r in rows
        ]

    def get_snapshot_at(self, t: float) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(
            "SELECT data FROM node_snapshots WHERE t <= ? ORDER BY t DESC LIMIT 1",
            (t,),
        ).fetchone()
        if row is None:
            return None
        return json.loads(row["data"])

    def get_latest_snapshot(self) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(
            "SELECT data FROM node_snapshots ORDER BY t DESC LIMIT 1",
        ).fetchone()
        if row is None:
            return None
        return json.loads(row["data"])

    def get_latest_worker_snapshot(self) -> Optional[List[Dict[str, Any]]]:
        row = self._conn.execute(
            "SELECT data FROM worker_snapshots ORDER BY t DESC LIMIT 1",
        ).fetchone()
        if row is None:
            return None
        return json.loads(row["data"])

    def get_prompt_text(self, node_id: str) -> Optional[str]:
        """Retrieve prompt text for a node from its EXPAND event metadata."""
        row = self._conn.execute(
            "SELECT meta FROM events WHERE event_type='EXPAND' AND node_id=? LIMIT 1",
            (node_id,),
        ).fetchone()
        if row is None:
            return None
        meta = json.loads(row["meta"])
        return meta.get("prompt_text")

    def get_all_prompts(self) -> Dict[str, str]:
        """Return {node_id: prompt_text} for all nodes with stored prompts."""
        rows = self._conn.execute(
            "SELECT node_id, meta FROM events WHERE event_type='EXPAND'",
        ).fetchall()
        result: Dict[str, str] = {}
        for r in rows:
            meta = json.loads(r["meta"])
            if "prompt_text" in meta:
                result[r["node_id"]] = meta["prompt_text"]
        return result

    def event_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) as cnt FROM events").fetchone()
        return row["cnt"]

    def close(self) -> None:
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None
