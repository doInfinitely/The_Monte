"""Tests for src/viz — snapshot, params, and server endpoints."""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from src.mcts.tree import MCTSTree
from src.mcts.parallel import WorkerPool
from src.mcts.events import EventStore
from src.viz.snapshot import tree_snapshot, compute_metrics
from src.viz.params import TuningParams


# ---------------------------------------------------------------------------
# tree_snapshot
# ---------------------------------------------------------------------------

class TestTreeSnapshot:
    def _make_tree(self):
        tree = MCTSTree()
        root = tree.add_node("root prompt", operator="init")
        child = tree.add_node("child prompt", parent_id=root.node_id, operator="mutate")
        root.N = 5
        root.W = 3.5
        child.N = 2
        child.W = 1.2
        return tree, root, child

    def test_basic_snapshot(self):
        tree, root, child = self._make_tree()
        snap = tree_snapshot(tree)
        assert snap["root_id"] == root.node_id
        assert snap["node_count"] == 2
        assert len(snap["nodes"]) == 2
        assert snap["workers"] == []

    def test_node_fields_present(self):
        tree, root, child = self._make_tree()
        snap = tree_snapshot(tree)
        node_map = {n["id"]: n for n in snap["nodes"]}
        child_snap = node_map[child.node_id]
        assert child_snap["parent_id"] == root.node_id
        assert child_snap["N"] == 2
        assert child_snap["depth"] == 1
        assert child_snap["operator"] == "mutate"
        assert "ucb" in child_snap
        assert "prompt_hash" in child_snap

    def test_root_ucb_is_zero(self):
        tree, root, _ = self._make_tree()
        snap = tree_snapshot(tree)
        node_map = {n["id"]: n for n in snap["nodes"]}
        assert node_map[root.node_id]["ucb"] == 0.0

    def test_with_worker_pool(self):
        tree, _, _ = self._make_tree()
        pool = WorkerPool(num_workers=2)
        snap = tree_snapshot(tree, worker_pool=pool)
        assert len(snap["workers"]) == 2


# ---------------------------------------------------------------------------
# TuningParams
# ---------------------------------------------------------------------------

class TestTuningParams:
    def test_defaults(self):
        p = TuningParams()
        assert p.c == 1.25
        assert p.vl_n == 1.0
        assert p.vl_w == 1.0

    def test_get(self):
        p = TuningParams(c=2.0, vl_n=0.5, vl_w=0.8)
        d = p.get()
        assert d == {"c": 2.0, "vl_n": 0.5, "vl_w": 0.8}

    def test_update(self):
        p = TuningParams()
        result = p.update(c=3.0, vl_w=2.0)
        assert result["old"]["c"] == 1.25
        assert result["new"]["c"] == 3.0
        assert result["new"]["vl_w"] == 2.0
        assert p.c == 3.0

    def test_update_partial(self):
        p = TuningParams(c=1.0, vl_n=1.0, vl_w=1.0)
        p.update(vl_n=0.5)
        assert p.vl_n == 0.5
        assert p.c == 1.0  # unchanged

    def test_update_negative_c_raises(self):
        p = TuningParams()
        with pytest.raises(ValueError, match="c must be >= 0"):
            p.update(c=-1.0)

    def test_update_negative_vl_n_raises(self):
        p = TuningParams()
        with pytest.raises(ValueError, match="vl_n must be >= 0"):
            p.update(vl_n=-0.5)

    def test_update_negative_vl_w_raises(self):
        p = TuningParams()
        with pytest.raises(ValueError, match="vl_w must be >= 0"):
            p.update(vl_w=-1.0)

    def test_update_logs_to_event_store(self, tmp_path):
        es = EventStore(db_path=str(tmp_path / "test_events.db"))
        p = TuningParams()
        p.update(c=2.0, event_store=es, source="test")
        events = es.get_events()
        assert any(e.event_type == "PARAM_CHANGE" for e in events)


# ---------------------------------------------------------------------------
# compute_metrics
# ---------------------------------------------------------------------------

class TestComputeMetrics:
    def test_empty_event_store(self, tmp_path):
        es = EventStore(db_path=str(tmp_path / "test_events.db"))
        m = compute_metrics(es, window_seconds=60.0)
        assert m["collision_rate"] == 0.0
        assert m["throughput"] == 0.0
        assert m["spread_entropy"] == 0.0
        assert m["event_count"] == 0

    def test_throughput_calculation(self, tmp_path):
        es = EventStore(db_path=str(tmp_path / "test_events.db"))
        # Log some EVAL_END events
        for i in range(6):
            es.log_event(
                worker_id=f"w-{i % 2}",
                event_type="EVAL_END",
                node_id=f"n-{i}",
            )
        m = compute_metrics(es, window_seconds=60.0)
        assert m["throughput"] == 6.0  # 6 evals / 1 min = 6 per min

    def test_collision_rate(self, tmp_path):
        es = EventStore(db_path=str(tmp_path / "test_events.db"))
        # 2 lock attempts, 1 followed by eval start
        es.log_event(worker_id="w-0", event_type="LOCK_ATTEMPT", node_id="n-0")
        es.log_event(worker_id="w-1", event_type="LOCK_ATTEMPT", node_id="n-1")
        es.log_event(worker_id="w-0", event_type="EVAL_START", node_id="n-0")
        # w-1's lock attempt had no eval start → collision
        m = compute_metrics(es, window_seconds=60.0)
        assert m["collision_rate"] == 0.5  # 1 collision / 2 attempts

    def test_metrics_with_tree(self, tmp_path):
        es = EventStore(db_path=str(tmp_path / "test_events.db"))
        tree = MCTSTree()
        root = tree.add_node("root")
        child = tree.add_node("child", parent_id=root.node_id)
        root.N = 10
        root.W = 5.0
        child.N = 3
        child.W = 2.0
        m = compute_metrics(es, tree=tree)
        assert "ucb_breakdown" in m


# ---------------------------------------------------------------------------
# Server endpoints (via TestClient)
# ---------------------------------------------------------------------------

class TestVizServer:
    @pytest.fixture(autouse=True)
    def _setup(self, tmp_path):
        """Configure viz module state before each test."""
        from src.viz import server as viz_server
        self.tree = MCTSTree()
        self.root = self.tree.add_node("root prompt", operator="init")
        self.child = self.tree.add_node("child", parent_id=self.root.node_id, operator="mutate")
        self.root.N = 5
        self.root.W = 3.0
        self.child.N = 2
        self.child.W = 1.0
        self.pool = WorkerPool(num_workers=1)
        self.es = EventStore(db_path=str(tmp_path / "viz_test.db"))
        self.params = TuningParams()
        viz_server.configure(self.tree, self.pool, self.es, self.params)
        yield
        # Reset globals
        viz_server._tree = None
        viz_server._pool = None
        viz_server._event_store = None
        viz_server._params = TuningParams()

    def _client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.viz.server import router
        app = FastAPI()
        app.include_router(router)
        return TestClient(app)

    def test_snapshot_endpoint(self):
        c = self._client()
        resp = c.get("/viz/snapshot")
        assert resp.status_code == 200
        data = resp.json()
        assert data["node_count"] == 2
        assert len(data["nodes"]) == 2

    def test_events_endpoint_empty(self):
        c = self._client()
        resp = c.get("/viz/events")
        assert resp.status_code == 200
        assert resp.json()["events"] == []

    def test_metrics_endpoint(self):
        c = self._client()
        resp = c.get("/viz/metrics?window=60")
        assert resp.status_code == 200
        data = resp.json()
        assert "collision_rate" in data
        assert "throughput" in data

    def test_params_get(self):
        c = self._client()
        resp = c.get("/viz/params")
        assert resp.status_code == 200
        assert resp.json() == {"c": 1.25, "vl_n": 1.0, "vl_w": 1.0}

    def test_params_post(self):
        c = self._client()
        resp = c.post("/viz/params", json={"c": 2.5})
        assert resp.status_code == 200
        data = resp.json()
        assert data["new"]["c"] == 2.5
        # Verify persisted
        resp2 = c.get("/viz/params")
        assert resp2.json()["c"] == 2.5

    def test_ucb_probe(self):
        c = self._client()
        resp = c.get(f"/viz/node/{self.root.node_id}/ucb_probe")
        assert resp.status_code == 200
        data = resp.json()
        assert data["node_id"] == self.root.node_id
        assert len(data["children"]) == 1

    def test_compare(self):
        c = self._client()
        resp = c.get(f"/viz/compare?a={self.root.node_id}&b={self.child.node_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["a"]["node_id"] == self.root.node_id
        assert data["b"]["node_id"] == self.child.node_id

    def test_compare_missing_node(self):
        c = self._client()
        resp = c.get(f"/viz/compare?a={self.root.node_id}&b=nonexistent")
        assert resp.status_code == 200
        assert "error" in resp.json()["b"]

    def test_dashboard_returns_html(self):
        c = self._client()
        resp = c.get("/viz/")
        assert resp.status_code == 200

    def test_snapshot_no_tree(self):
        from src.viz import server as viz_server
        viz_server._tree = None
        c = self._client()
        resp = c.get("/viz/snapshot")
        assert resp.status_code == 200
        assert resp.json() == {"error": "No MCTS run active"}
