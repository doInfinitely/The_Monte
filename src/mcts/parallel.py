"""Worker pool, hard locks, and virtual loss management."""
from __future__ import annotations

import time
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .tree import MCTSNode, MCTSTree


# -- virtual loss helpers --------------------------------------------------

def apply_virtual_loss(tree: MCTSTree, path: List[str], delta: int = 1) -> None:
    """Increment VL on every node in *path* by *delta*."""
    for nid in path:
        tree.nodes[nid].VL += delta


def release_virtual_loss(tree: MCTSTree, path: List[str]) -> None:
    """Decrement VL on every node in *path* (floor at 0)."""
    for nid in path:
        node = tree.nodes[nid]
        node.VL = max(node.VL - 1, 0)


# -- hard lock helpers -----------------------------------------------------

def try_lock(node: MCTSNode, worker_id: str) -> bool:
    """Attempt to hard-lock *node* for *worker_id*. Returns True on success."""
    if node.locked_by is not None:
        return False
    node.locked_by = worker_id
    node.locked_at = time.time()
    return True


def unlock(node: MCTSNode, worker_id: str) -> None:
    """Release the hard lock held by *worker_id*."""
    if node.locked_by == worker_id:
        node.locked_by = None
        node.locked_at = None


# -- worker state ----------------------------------------------------------

class WorkerState(str, Enum):
    IDLE = "idle"
    SELECTING = "selecting"
    WAITING_FOR_LOCK = "waiting_for_lock"
    EVALUATING = "evaluating"
    BACKPROP = "backprop"


@dataclass
class WorkerInfo:
    """Live state of a single MCTS worker."""
    worker_id: str
    state: WorkerState = WorkerState.IDLE
    current_path: List[str] = field(default_factory=list)
    locked_leaf: Optional[str] = None
    current_batch_id: Optional[str] = None
    state_since: float = field(default_factory=time.time)

    def set_state(self, new_state: WorkerState) -> None:
        self.state = new_state
        self.state_since = time.time()


class WorkerPool:
    """Tracks N workers, collisions, and throughput."""

    def __init__(self, num_workers: int) -> None:
        self.workers: Dict[str, WorkerInfo] = {}
        for i in range(num_workers):
            wid = f"w-{i}"
            self.workers[wid] = WorkerInfo(worker_id=wid)
        self.collision_count: int = 0
        self.eval_count: int = 0
        self._lock = threading.Lock()

    def get_worker(self, worker_id: str) -> WorkerInfo:
        return self.workers[worker_id]

    def record_collision(self) -> None:
        with self._lock:
            self.collision_count += 1

    def record_eval(self) -> None:
        with self._lock:
            self.eval_count += 1

    def snapshot(self) -> List[Dict]:
        out = []
        for w in self.workers.values():
            out.append({
                "worker_id": w.worker_id,
                "state": w.state.value,
                "current_path": list(w.current_path),
                "locked_leaf": w.locked_leaf,
                "current_batch_id": w.current_batch_id,
                "state_since": w.state_since,
            })
        return out
