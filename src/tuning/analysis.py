"""Metrics computation and diagnostic functions for MCTS tuning."""
from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional

from ..mcts.tree import MCTSTree
from ..mcts.events import MCTSEvent
from ..mcts.ucb import ucb_components


def collision_rate(events: List[MCTSEvent], window: float = 120.0) -> float:
    """Lock-attempt failure rate within the time window."""
    cutoff = time.time() - window
    recent = [e for e in events if e.t >= cutoff]
    lock_attempts = [e for e in recent if e.event_type == "LOCK_ATTEMPT"]
    eval_starts = [e for e in recent if e.event_type == "EVAL_START"]
    eval_set = {(e.worker_id, e.node_id) for e in eval_starts}
    if not lock_attempts:
        return 0.0
    collisions = sum(
        1 for la in lock_attempts
        if (la.worker_id, la.node_id) not in eval_set
    )
    return collisions / len(lock_attempts)


def worker_spread_entropy(events: List[MCTSEvent], window: float = 120.0) -> float:
    """Shannon entropy over depth-2 ancestor buckets from recent evaluations."""
    cutoff = time.time() - window
    recent = [e for e in events if e.t >= cutoff and e.event_type == "EVAL_START"]
    buckets: Dict[str, int] = {}
    for e in recent:
        if len(e.path) >= 3:
            ancestor = e.path[2]
        else:
            ancestor = e.node_id
        buckets[ancestor] = buckets.get(ancestor, 0) + 1

    total = sum(buckets.values())
    if total == 0:
        return 0.0
    entropy = 0.0
    for count in buckets.values():
        p = count / total
        if p > 0:
            entropy -= p * math.log2(p)
    return entropy


def reward_vs_visits(tree: MCTSTree) -> List[Dict[str, Any]]:
    """Scatter data (N, Q) for each visited node."""
    return [
        {"node_id": n.node_id, "N": n.N, "Q": n.Q, "operator": n.created_by_operator}
        for n in tree.nodes.values()
        if n.N > 0
    ]


def ucb_breakdown(
    tree: MCTSTree,
    top_k: int = 10,
    c: float = 1.25,
    vl_n: float = 1.0,
    vl_w: float = 1.0,
) -> List[Dict[str, Any]]:
    """UCB component breakdown for top-K nodes by visit count."""
    visited = sorted(
        [n for n in tree.nodes.values() if n.N > 0],
        key=lambda n: n.N,
        reverse=True,
    )[:top_k]
    result = []
    for n in visited:
        if n.parent_id:
            parent = tree.get_node(n.parent_id)
            result.append(ucb_components(n, parent, c, vl_n, vl_w))
    return result


def diagnose(metrics: Dict[str, Any]) -> List[str]:
    """Return a list of diagnostic strings based on current metrics."""
    issues: List[str] = []
    cr = metrics.get("collision_rate", 0.0)
    entropy = metrics.get("spread_entropy", 0.0)
    tree: Optional[MCTSTree] = metrics.get("tree")

    if cr > 0.3:
        issues.append(f"dogpiling detected (collision_rate={cr:.2f})")

    if entropy > 3.5:
        issues.append(f"over-exploring (spread_entropy={entropy:.2f})")

    if entropy < 0.5 and entropy > 0:
        issues.append(f"under-exploring (spread_entropy={entropy:.2f})")

    if tree:
        nodes = list(tree.nodes.values())
        total_n = sum(n.N for n in nodes)
        if total_n > 0:
            max_branch_n = 0
            if tree.root_id:
                for cid in tree.get_node(tree.root_id).children:
                    branch_n = sum(
                        n.N for n in nodes if _is_ancestor(tree, cid, n.node_id)
                    )
                    max_branch_n = max(max_branch_n, branch_n)
                if max_branch_n / max(total_n, 1) > 0.8:
                    issues.append("single-branch dominance (>80% visits in one branch)")

        vl_nodes = [n for n in nodes if n.VL > n.N and n.VL > 0]
        if len(vl_nodes) > len(nodes) * 0.2:
            issues.append(f"VL starvation ({len(vl_nodes)} nodes with VL > N)")

        unvisited = [n for n in nodes if n.N == 0]
        if len(nodes) > 5 and len(unvisited) / len(nodes) > 0.7:
            issues.append(f"tree spam ({len(unvisited)}/{len(nodes)} nodes unvisited)")

    if not issues:
        issues.append("healthy — no issues detected")

    return issues


def _is_ancestor(tree: MCTSTree, ancestor_id: str, node_id: str) -> bool:
    """Check if *ancestor_id* is on the path from *node_id* to root."""
    cur: Optional[str] = node_id
    while cur is not None:
        if cur == ancestor_id:
            return True
        cur = tree.nodes[cur].parent_id
    return False
