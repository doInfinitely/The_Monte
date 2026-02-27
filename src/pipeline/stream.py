"""SSE event types and StreamEmitter for pipeline progress streaming."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional


class SSEEventType(str, Enum):
    """Server-Sent Event types emitted during a pipeline run."""

    RUN_START = "RUN_START"
    STAGE_START = "STAGE_START"
    STAGE_COMPLETE = "STAGE_COMPLETE"
    STAGE_ERROR = "STAGE_ERROR"
    RUN_COMPLETE = "RUN_COMPLETE"
    RUN_ERROR = "RUN_ERROR"
    PROGRESS = "PROGRESS"


@dataclass
class SSEEvent:
    """A single SSE event with type, payload, and timestamp."""

    event: SSEEventType
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_sse_dict(self) -> Dict[str, Any]:
        """Convert to a dict suitable for SSE serialization."""
        return {
            "event": self.event.value,
            "data": self.data,
            "timestamp": self.timestamp,
        }


class StreamEmitter:
    """Collects SSE events and dispatches them to registered callbacks.

    Optional — the orchestrator works without it. When provided, the
    emitter collects events for later replay and notifies any registered
    callback functions in real-time.

    Example::

        emitter = StreamEmitter()
        emitter.on_event(lambda e: print(e.event))
        emitter.run_start(run_id="abc")
        emitter.stage_start("id")
        emitter.stage_complete("id", result={"candidates": 3})
        emitter.run_complete(run_id="abc")
        assert len(emitter.events) == 4
    """

    def __init__(self) -> None:
        self._events: List[SSEEvent] = []
        self._callbacks: List[Callable[[SSEEvent], Any]] = []

    @property
    def events(self) -> List[SSEEvent]:
        """Return a copy of the collected events."""
        return list(self._events)

    def on_event(self, callback: Callable[[SSEEvent], Any]) -> None:
        """Register a callback invoked for each emitted event."""
        self._callbacks.append(callback)

    def _emit(self, event: SSEEvent) -> None:
        self._events.append(event)
        for cb in self._callbacks:
            cb(event)

    # -- convenience methods ---------------------------------------------------

    def run_start(self, run_id: str, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.RUN_START,
            data={"run_id": run_id, **extra},
        ))

    def stage_start(self, stage: str, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.STAGE_START,
            data={"stage": stage, **extra},
        ))

    def stage_complete(self, stage: str, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.STAGE_COMPLETE,
            data={"stage": stage, **extra},
        ))

    def stage_error(self, stage: str, error: str, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.STAGE_ERROR,
            data={"stage": stage, "error": error, **extra},
        ))

    def run_complete(self, run_id: str, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.RUN_COMPLETE,
            data={"run_id": run_id, **extra},
        ))

    def run_error(self, run_id: str, error: str, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.RUN_ERROR,
            data={"run_id": run_id, "error": error, **extra},
        ))

    def progress(self, stage: str, pct: float, **extra: Any) -> None:
        self._emit(SSEEvent(
            event=SSEEventType.PROGRESS,
            data={"stage": stage, "pct": pct, **extra},
        ))
