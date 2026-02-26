"""Tests for src.mcts.parallel — worker pool, locks, virtual loss."""
from src.mcts.tree import MCTSTree
from src.mcts.parallel import (
    apply_virtual_loss,
    release_virtual_loss,
    try_lock,
    unlock,
    WorkerPool,
    WorkerState,
    WorkerInfo,
)


def _make_tree_with_path():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("a", parent_id="r", node_id="a")
    tree.add_node("b", parent_id="a", node_id="b")
    return tree, ["r", "a", "b"]


def test_apply_virtual_loss():
    tree, path = _make_tree_with_path()
    apply_virtual_loss(tree, path)
    for nid in path:
        assert tree.get_node(nid).VL == 1
    apply_virtual_loss(tree, path)
    for nid in path:
        assert tree.get_node(nid).VL == 2


def test_release_virtual_loss():
    tree, path = _make_tree_with_path()
    apply_virtual_loss(tree, path)
    apply_virtual_loss(tree, path)
    release_virtual_loss(tree, path)
    for nid in path:
        assert tree.get_node(nid).VL == 1
    release_virtual_loss(tree, path)
    for nid in path:
        assert tree.get_node(nid).VL == 0


def test_release_vl_floor_zero():
    tree, path = _make_tree_with_path()
    release_virtual_loss(tree, path)  # VL was 0
    for nid in path:
        assert tree.get_node(nid).VL == 0


def test_try_lock_success():
    tree = MCTSTree()
    node = tree.add_node("x", node_id="x")
    assert try_lock(node, "w-0") is True
    assert node.locked_by == "w-0"
    assert node.locked_at is not None


def test_try_lock_fail_already_locked():
    tree = MCTSTree()
    node = tree.add_node("x", node_id="x")
    try_lock(node, "w-0")
    assert try_lock(node, "w-1") is False
    assert node.locked_by == "w-0"  # unchanged


def test_unlock():
    tree = MCTSTree()
    node = tree.add_node("x", node_id="x")
    try_lock(node, "w-0")
    unlock(node, "w-0")
    assert node.locked_by is None
    assert node.locked_at is None


def test_unlock_wrong_worker():
    tree = MCTSTree()
    node = tree.add_node("x", node_id="x")
    try_lock(node, "w-0")
    unlock(node, "w-1")  # wrong worker
    assert node.locked_by == "w-0"  # still locked


def test_worker_pool_creation():
    pool = WorkerPool(num_workers=4)
    assert len(pool.workers) == 4
    assert all(w.state == WorkerState.IDLE for w in pool.workers.values())


def test_worker_state_transitions():
    info = WorkerInfo(worker_id="w-0")
    assert info.state == WorkerState.IDLE
    info.set_state(WorkerState.EVALUATING)
    assert info.state == WorkerState.EVALUATING


def test_worker_pool_collision_tracking():
    pool = WorkerPool(num_workers=2)
    pool.record_collision()
    pool.record_collision()
    assert pool.collision_count == 2


def test_worker_pool_snapshot():
    pool = WorkerPool(num_workers=2)
    snap = pool.snapshot()
    assert len(snap) == 2
    assert all("worker_id" in s for s in snap)
    assert all("state" in s for s in snap)
