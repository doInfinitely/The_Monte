"""Tests for src/pipeline/stream — SSE event types and StreamEmitter."""
from src.pipeline.stream import SSEEventType, SSEEvent, StreamEmitter


# -- SSEEventType --------------------------------------------------------------

def test_event_types_exist():
    """All expected event types are defined."""
    expected = {"RUN_START", "STAGE_START", "STAGE_COMPLETE", "STAGE_ERROR",
                "RUN_COMPLETE", "RUN_ERROR", "PROGRESS"}
    actual = {e.value for e in SSEEventType}
    assert expected == actual


def test_event_type_is_str():
    """Event types are string enums."""
    assert isinstance(SSEEventType.RUN_START, str)
    assert SSEEventType.RUN_START == "RUN_START"


# -- SSEEvent ------------------------------------------------------------------

def test_sse_event_to_sse_dict():
    evt = SSEEvent(event=SSEEventType.RUN_START, data={"run_id": "abc"}, timestamp=1000.0)
    d = evt.to_sse_dict()
    assert d["event"] == "RUN_START"
    assert d["data"]["run_id"] == "abc"
    assert d["timestamp"] == 1000.0


def test_sse_event_default_timestamp():
    evt = SSEEvent(event=SSEEventType.PROGRESS, data={})
    assert evt.timestamp > 0


def test_sse_event_default_data():
    evt = SSEEvent(event=SSEEventType.RUN_COMPLETE)
    assert evt.data == {}


# -- StreamEmitter -------------------------------------------------------------

def test_emitter_lifecycle():
    """Emitter collects events through a full lifecycle."""
    em = StreamEmitter()
    em.run_start(run_id="r1")
    em.stage_start("id")
    em.stage_complete("id", candidates=3)
    em.progress("comps", pct=0.5)
    em.stage_error("comps", error="timeout")
    em.run_complete(run_id="r1")

    assert len(em.events) == 6
    assert em.events[0].event == SSEEventType.RUN_START
    assert em.events[-1].event == SSEEventType.RUN_COMPLETE


def test_emitter_callbacks():
    """Registered callbacks are invoked for each event."""
    received = []
    em = StreamEmitter()
    em.on_event(lambda e: received.append(e))

    em.run_start(run_id="test")
    em.stage_start("id")

    assert len(received) == 2
    assert received[0].event == SSEEventType.RUN_START


def test_emitter_events_immutable_copy():
    """The events property returns a copy, not the internal list."""
    em = StreamEmitter()
    em.run_start(run_id="x")

    events1 = em.events
    em.stage_start("id")
    events2 = em.events

    assert len(events1) == 1
    assert len(events2) == 2


def test_emitter_run_error():
    em = StreamEmitter()
    em.run_error(run_id="fail", error="crash")
    assert em.events[0].event == SSEEventType.RUN_ERROR
    assert em.events[0].data["error"] == "crash"


def test_emitter_extra_kwargs():
    """Extra keyword args are passed through to data dict."""
    em = StreamEmitter()
    em.stage_complete("pricing", median=50.0, confidence="high")
    evt = em.events[0]
    assert evt.data["median"] == 50.0
    assert evt.data["confidence"] == "high"
