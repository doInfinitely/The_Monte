"""Tests for src.mcts.tree — MCTSNode and MCTSTree."""
from src.mcts.tree import MCTSNode, MCTSTree


def test_add_root_node():
    tree = MCTSTree()
    root = tree.add_node("base prompt", operator="root", node_id="r")
    assert tree.root_id == "r"
    assert root.depth == 0
    assert root.parent_id is None
    assert tree.node_count() == 1


def test_add_child_node():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    child = tree.add_node("child prompt", parent_id="r", operator="tight_json", node_id="c1")
    assert child.depth == 1
    assert child.parent_id == "r"
    assert "c1" in tree.get_node("r").children


def test_get_children():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("a", parent_id="r", node_id="a")
    tree.add_node("b", parent_id="r", node_id="b")
    children = tree.get_children("r")
    assert len(children) == 2
    assert {c.node_id for c in children} == {"a", "b"}


def test_path_to_root():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("a", parent_id="r", node_id="a")
    tree.add_node("b", parent_id="a", node_id="b")
    path = tree.path_to_root("b")
    assert path == ["b", "a", "r"]


def test_get_leaves():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("a", parent_id="r", node_id="a")
    tree.add_node("b", parent_id="r", node_id="b")
    tree.add_node("c", parent_id="a", node_id="c")
    leaves = tree.get_leaves()
    assert {l.node_id for l in leaves} == {"b", "c"}


def test_q_property():
    tree = MCTSTree()
    node = tree.add_node("test", node_id="n")
    assert node.Q == 0.0
    node.N = 4
    node.W = 2.0
    assert node.Q == 0.5


def test_snapshot_serializable():
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("child", parent_id="r", node_id="c")
    snap = tree.snapshot()
    assert snap["root_id"] == "r"
    assert snap["node_count"] == 2
    assert len(snap["nodes"]) == 2
    # ensure all values are JSON-safe types
    import json
    json.dumps(snap)  # should not raise


def test_node_count():
    tree = MCTSTree()
    assert tree.node_count() == 0
    tree.add_node("a", node_id="a")
    tree.add_node("b", parent_id="a", node_id="b")
    assert tree.node_count() == 2


def test_prompt_hash_consistent():
    tree = MCTSTree()
    n1 = tree.add_node("same prompt", node_id="a")
    n2 = tree.add_node("same prompt", parent_id="a", node_id="b")
    assert n1.prompt_hash == n2.prompt_hash
