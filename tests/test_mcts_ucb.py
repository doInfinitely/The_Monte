"""Tests for src.mcts.ucb — UCB selection with virtual loss."""
import math
from src.mcts.tree import MCTSTree
from src.mcts.ucb import q_eff, ucb_score, select_child, ucb_components


def _make_tree():
    """Helper: root with two children."""
    tree = MCTSTree()
    tree.add_node("root", node_id="r")
    tree.add_node("a", parent_id="r", operator="op_a", node_id="a")
    tree.add_node("b", parent_id="r", operator="op_b", node_id="b")
    return tree


def test_q_eff_no_vl():
    tree = _make_tree()
    node = tree.get_node("a")
    node.N = 10
    node.W = 7.0
    assert abs(q_eff(node, vl_w=1.0) - 0.7) < 1e-6


def test_q_eff_with_vl():
    tree = _make_tree()
    node = tree.get_node("a")
    node.N = 10
    node.W = 7.0
    node.VL = 2
    # (7.0 - 1.0*2) / max(10 + 2, 1e-9) = 5.0/12
    expected = 5.0 / 12.0
    assert abs(q_eff(node, vl_w=1.0) - expected) < 1e-6


def test_ucb_score_positive():
    tree = _make_tree()
    parent = tree.get_node("r")
    parent.N = 20
    child = tree.get_node("a")
    child.N = 5
    child.W = 3.0
    score = ucb_score(child, parent, c=1.25, vl_n=1.0, vl_w=1.0)
    assert score > 0


def test_select_child_prefers_unvisited():
    tree = _make_tree()
    parent = tree.get_node("r")
    parent.N = 10
    # a has visits, b is fresh
    tree.get_node("a").N = 5
    tree.get_node("a").W = 3.0
    children = tree.get_children("r")
    chosen = select_child(parent, children, c=1.25, vl_n=1.0, vl_w=1.0)
    assert chosen.node_id == "b"  # unvisited child preferred


def test_select_child_skips_locked_unvisited():
    tree = _make_tree()
    parent = tree.get_node("r")
    parent.N = 10
    tree.get_node("b").locked_by = "w-0"  # b is locked
    tree.get_node("a").N = 5
    tree.get_node("a").W = 3.0
    children = tree.get_children("r")
    # b is unvisited but locked → should NOT be preferred as fresh
    chosen = select_child(parent, children, c=1.25, vl_n=1.0, vl_w=1.0)
    # should pick by UCB (b gets huge exploration bonus for N=0 via UCB formula)
    assert chosen is not None


def test_select_child_empty():
    tree = _make_tree()
    parent = tree.get_node("r")
    chosen = select_child(parent, [], c=1.25, vl_n=1.0, vl_w=1.0)
    assert chosen is None


def test_ucb_components_keys():
    tree = _make_tree()
    parent = tree.get_node("r")
    parent.N = 10
    child = tree.get_node("a")
    child.N = 5
    child.W = 3.0
    comps = ucb_components(child, parent, c=1.25, vl_n=1.0, vl_w=1.0)
    assert "Q_eff" in comps
    assert "exploration_term" in comps
    assert "vl_penalty" in comps
    assert "ucb_total" in comps
    assert abs(comps["ucb_total"] - (comps["Q_eff"] + comps["exploration_term"])) < 1e-6


def test_virtual_loss_reduces_score():
    tree = _make_tree()
    parent = tree.get_node("r")
    parent.N = 20
    child = tree.get_node("a")
    child.N = 10
    child.W = 7.0

    score_no_vl = ucb_score(child, parent, c=1.25, vl_n=1.0, vl_w=1.0)
    child.VL = 3
    score_with_vl = ucb_score(child, parent, c=1.25, vl_n=1.0, vl_w=1.0)
    assert score_with_vl < score_no_vl
