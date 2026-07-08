"""State snapshot generation for visualization."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from ..mcts.tree import MCTSTree
from ..mcts.ucb import ucb_components
from ..mcts.parallel import WorkerPool
from ..mcts.events import EventStore


def tree_snapshot(
    tree: MCTSTree,
    worker_pool: Optional[WorkerPool] = None,
    c: float = 1.25,
    vl_n: float = 1.0,
    vl_w: float = 1.0,
) -> Dict[str, Any]:
    """JSON-serializable dict with all nodes + worker states."""
    nodes = []
    for n in tree.nodes.values():
        parent = tree.get_node(n.parent_id) if n.parent_id else None
        ucb_val = 0.0
        if parent is not None:
            comps = ucb_components(n, parent, c, vl_n, vl_w)
            ucb_val = comps["ucb_total"]

        nodes.append({
            "id": n.node_id,
            "parent_id": n.parent_id,
            "Q": n.Q,
            "N": n.N,
            "W": n.W,
            "ucb": ucb_val,
            "VL": n.VL,
            "locked_by": n.locked_by,
            "operator": n.created_by_operator,
            "depth": n.depth,
            "children": list(n.children),
            "prompt_hash": n.prompt_hash,
            "prompt_text": n.prompt_text,
        })

    workers = worker_pool.snapshot() if worker_pool else []

    return {
        "root_id": tree.root_id,
        "node_count": tree.node_count(),
        "nodes": nodes,
        "workers": workers,
    }


def compute_metrics(
    event_store: EventStore,
    window_seconds: float = 60.0,
    tree: Optional[MCTSTree] = None,
    c: float = 1.25,
    vl_n: float = 1.0,
    vl_w: float = 1.0,
) -> Dict[str, Any]:
    """Compute tuning metrics from event store within a time window."""
    import time as _time
    now = _time.time()
    since = now - window_seconds
    events = event_store.get_events(since_t=since)

    # collision rate: LOCK_ATTEMPT events that were not followed by EVAL_START
    lock_attempts = [e for e in events if e.event_type == "LOCK_ATTEMPT"]
    eval_starts = [e for e in events if e.event_type == "EVAL_START"]
    eval_worker_set = {(e.worker_id, e.node_id) for e in eval_starts}
    collisions = sum(
        1 for la in lock_attempts
        if (la.worker_id, la.node_id) not in eval_worker_set
    )
    collision_rate = collisions / max(len(lock_attempts), 1)

    # throughput: EVAL_END count per minute
    eval_ends = [e for e in events if e.event_type == "EVAL_END"]
    elapsed_min = max(window_seconds / 60.0, 1 / 60.0)
    throughput = len(eval_ends) / elapsed_min

    # spread entropy: Shannon entropy over depth-2 ancestor buckets
    depth2_buckets: Dict[str, int] = {}
    for e in events:
        if e.event_type == "EVAL_START" and len(e.path) >= 3:
            ancestor = e.path[2]
            depth2_buckets[ancestor] = depth2_buckets.get(ancestor, 0) + 1
        elif e.event_type == "EVAL_START" and e.node_id:
            depth2_buckets[e.node_id] = depth2_buckets.get(e.node_id, 0) + 1

    total_bucket = sum(depth2_buckets.values()) or 1
    spread_entropy = 0.0
    for count in depth2_buckets.values():
        p = count / total_bucket
        if p > 0:
            spread_entropy -= p * math.log2(p)

    # UCB component breakdown for top-K nodes
    ucb_breakdown: List[Dict[str, Any]] = []
    if tree and tree.root_id:
        all_nodes = list(tree.nodes.values())
        # sort by visit count descending
        all_nodes.sort(key=lambda n: n.N, reverse=True)
        top_k = all_nodes[:10]
        for n in top_k:
            if n.parent_id:
                parent = tree.get_node(n.parent_id)
                ucb_breakdown.append(ucb_components(n, parent, c, vl_n, vl_w))

    return {
        "collision_rate": collision_rate,
        "throughput": throughput,
        "spread_entropy": spread_entropy,
        "ucb_breakdown": ucb_breakdown,
        "window_seconds": window_seconds,
        "event_count": len(events),
    }
