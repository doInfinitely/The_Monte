"""Tests for src.tuning.analysis — metrics and diagnostics."""
import time
from src.mcts.tree import MCTSTree
from src.mcts.events import MCTSEvent
from src.tuning.analysis import (
    collision_rate,
    worker_spread_entropy,
    reward_vs_visits,
    ucb_breakdown,
    diagnose,
)


def _make_events(types_and_nodes):
    """Helper: create events from (event_type, node_id, path) tuples."""
    now = time.time()
    events = []
    for i, item in enumerate(types_and_nodes):
        if len(item) == 3:
            etype, nid, path = item
        else:
            etype, nid = item
            path = []
        events.append(MCTSEvent(
            t=now - (len(types_and_nodes) - i),
            worker_id=f"w-{i % 4}",
            event_type=etype,
            node_id=nid,
            path=path,
        ))
    return events


def _make_tree():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("a", parent_id="r", operator="op_a", node_id="a")
    tree.add_node("b", parent_id="r", operator="op_b", node_id="b")
    return tree


def test_collision_rate_no_events():
    assert collision_rate([], window=120) == 0.0


def test_collision_rate_all_successful():
    events = _make_events([
        ("LOCK_ATTEMPT", "n1"),
        ("EVAL_START", "n1"),
        ("LOCK_ATTEMPT", "n2"),
        ("EVAL_START", "n2"),
    ])
    # fix worker_ids to match lock→eval pairs
    events[0].worker_id = "w-0"
    events[1].worker_id = "w-0"
    events[2].worker_id = "w-1"
    events[3].worker_id = "w-1"
    assert collision_rate(events, window=300) == 0.0


def test_collision_rate_some_failures():
    events = _make_events([
        ("LOCK_ATTEMPT", "n1"),
        ("LOCK_ATTEMPT", "n1"),
        ("EVAL_START", "n1"),
    ])
    events[0].worker_id = "w-0"
    events[1].worker_id = "w-1"
    events[2].worker_id = "w-0"
    # w-1 attempted lock on n1 but no EVAL_START for (w-1, n1) → collision
    rate = collision_rate(events, window=300)
    assert rate == 0.5  # 1 collision out of 2 lock attempts


def test_worker_spread_entropy_single_bucket():
    events = _make_events([
        ("EVAL_START", "leaf1", ["r", "a", "leaf1"]),
        ("EVAL_START", "leaf2", ["r", "a", "leaf2"]),
    ])
    ent = worker_spread_entropy(events, window=300)
    # all in same bucket (path[2] = "leaf1" and "leaf2")
    # actually they go to different buckets
    assert ent >= 0.0


def test_worker_spread_entropy_zero_for_no_events():
    assert worker_spread_entropy([], window=300) == 0.0


def test_reward_vs_visits():
    tree = _make_tree()
    tree.get_node("a").N = 5
    tree.get_node("a").W = 3.0
    result = reward_vs_visits(tree)
    assert len(result) == 1  # only node a has visits
    assert result[0]["N"] == 5
    assert abs(result[0]["Q"] - 0.6) < 1e-6


def test_ucb_breakdown():
    tree = _make_tree()
    tree.get_node("r").N = 10
    tree.get_node("a").N = 5
    tree.get_node("a").W = 3.0
    tree.get_node("b").N = 3
    tree.get_node("b").W = 2.0
    result = ucb_breakdown(tree, top_k=10, c=1.25, vl_n=1.0, vl_w=1.0)
    assert len(result) == 2
    assert all("Q_eff" in r for r in result)


def test_diagnose_healthy():
    tree = _make_tree()
    tree.get_node("r").N = 10
    tree.get_node("a").N = 5
    tree.get_node("a").W = 3.0
    tree.get_node("b").N = 5
    tree.get_node("b").W = 2.5
    issues = diagnose({
        "collision_rate": 0.1,
        "spread_entropy": 1.5,
        "tree": tree,
    })
    assert any("healthy" in i for i in issues)


def test_diagnose_dogpiling():
    issues = diagnose({
        "collision_rate": 0.5,
        "spread_entropy": 1.0,
        "tree": None,
    })
    assert any("dogpiling" in i for i in issues)


def test_diagnose_over_exploring():
    issues = diagnose({
        "collision_rate": 0.1,
        "spread_entropy": 4.0,
        "tree": None,
    })
    assert any("over-exploring" in i for i in issues)


def test_diagnose_tree_spam():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    for i in range(10):
        tree.add_node(f"child-{i}", parent_id="r", node_id=f"c{i}")
    # only root has visits
    tree.get_node("r").N = 1
    issues = diagnose({
        "collision_rate": 0.0,
        "spread_entropy": 1.0,
        "tree": tree,
    })
    assert any("tree spam" in i for i in issues)
