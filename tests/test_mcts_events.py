"""Tests for src.mcts.events — EventStore."""
import os
import tempfile
from src.mcts.events import EventStore, EventType


def _make_store():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return EventStore(db_path=path), path


def test_log_and_retrieve_event():
    store, path = _make_store()
    try:
        store.log_event("w-0", "EVAL_START", "node-1", path=["r", "node-1"], meta={"batch_id": "abc"})
        events = store.get_events()
        assert len(events) == 1
        assert events[0].worker_id == "w-0"
        assert events[0].event_type == "EVAL_START"
        assert events[0].node_id == "node-1"
        assert events[0].path == ["r", "node-1"]
        assert events[0].meta["batch_id"] == "abc"
    finally:
        store.close()
        os.unlink(path)


def test_event_count():
    store, path = _make_store()
    try:
        assert store.event_count() == 0
        store.log_event("w-0", "EVAL_START", "n1")
        store.log_event("w-1", "EVAL_END", "n2")
        assert store.event_count() == 2
    finally:
        store.close()
        os.unlink(path)


def test_node_snapshot():
    store, path = _make_store()
    try:
        store.log_node_snapshot({"nodes": [{"id": "r", "N": 5}]})
        snap = store.get_latest_snapshot()
        assert snap is not None
        assert snap["nodes"][0]["id"] == "r"
    finally:
        store.close()
        os.unlink(path)


def test_worker_snapshot():
    store, path = _make_store()
    try:
        store.log_worker_snapshot([{"worker_id": "w-0", "state": "idle"}])
        snap = store.get_latest_worker_snapshot()
        assert snap is not None
        assert snap[0]["worker_id"] == "w-0"
    finally:
        store.close()
        os.unlink(path)


def test_get_events_time_filter():
    store, path = _make_store()
    try:
        import time
        t_before = time.time()
        store.log_event("w-0", "EVAL_START", "n1")
        time.sleep(0.05)
        t_mid = time.time()
        time.sleep(0.05)
        store.log_event("w-0", "EVAL_END", "n1")

        # only events after t_mid
        events = store.get_events(since_t=t_mid)
        assert len(events) == 1
        assert events[0].event_type == "EVAL_END"
    finally:
        store.close()
        os.unlink(path)


def test_event_type_enum():
    assert EventType.SELECT_PATH.value == "SELECT_PATH"
    assert EventType.PARAM_CHANGE.value == "PARAM_CHANGE"


def test_get_snapshot_at_returns_none_for_empty():
    store, path = _make_store()
    try:
        assert store.get_snapshot_at(0.0) is None
    finally:
        store.close()
        os.unlink(path)
