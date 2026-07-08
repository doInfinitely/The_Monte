"""Live parameter adjustment for MCTS UCB tuning."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional

from ..mcts.events import EventStore


@dataclass
class TuningParams:
    """Current UCB + virtual loss parameters (mutable, thread-safe reads)."""
    c: float = 1.25
    vl_n: float = 1.0
    vl_w: float = 1.0
    _lock: threading.Lock = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        object.__setattr__(self, "_lock", threading.Lock())

    def get(self) -> Dict[str, float]:
        return {"c": self.c, "vl_n": self.vl_n, "vl_w": self.vl_w}

    def update(
        self,
        c: Optional[float] = None,
        vl_n: Optional[float] = None,
        vl_w: Optional[float] = None,
        event_store: Optional[EventStore] = None,
        source: str = "human",
    ) -> Dict[str, Any]:
        """Update params with validation. Returns old + new values."""
        old = self.get()
        with self._lock:
            if c is not None:
                if c < 0:
                    raise ValueError("c must be >= 0")
                self.c = c
            if vl_n is not None:
                if vl_n < 0:
                    raise ValueError("vl_n must be >= 0")
                self.vl_n = vl_n
            if vl_w is not None:
                if vl_w < 0:
                    raise ValueError("vl_w must be >= 0")
                self.vl_w = vl_w
        new = self.get()

        if event_store is not None:
            event_store.log_event(
                worker_id=source,
                event_type="PARAM_CHANGE",
                node_id="",
                meta={"old": old, "new": new},
            )

        return {"old": old, "new": new}
