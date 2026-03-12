"""Tool definitions for the MCTS tuning agent (Claude tool_use format)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..mcts.tree import MCTSTree
from ..mcts.parallel import WorkerPool
from ..mcts.events import EventStore
from ..mcts.ucb import ucb_components
from ..viz.params import TuningParams
from .analysis import (
    collision_rate,
    worker_spread_entropy,
    reward_vs_visits,
    ucb_breakdown,
    diagnose,
)

# -- tool definitions (provider-neutral) -----------------------------------

_TOOLS = [
    {
        "name": "get_tree_snapshot",
        "description": "Returns current tree state — all nodes with N, Q, VL, depth, operator, lock status.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_worker_status",
        "description": "Returns all worker states, collision rate, eval throughput.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_tuning_metrics",
        "description": "Returns collision rate, spread entropy, reward-vs-visits summary, UCB breakdown.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_node_ucb_probe",
        "description": "Returns UCB component breakdown for a node's children.",
        "parameters": {
            "type": "object",
            "properties": {"node_id": {"type": "string"}},
            "required": ["node_id"],
        },
    },
    {
        "name": "get_events",
        "description": "Returns recent event log entries.",
        "parameters": {
            "type": "object",
            "properties": {"last_n_minutes": {"type": "number", "default": 5}},
            "required": [],
        },
    },
    {
        "name": "adjust_params",
        "description": "Applies new UCB/VL parameters. Requires human approval unless auto-mode.",
        "parameters": {
            "type": "object",
            "properties": {
                "c": {"type": "number"},
                "vl_n": {"type": "number"},
                "vl_w": {"type": "number"},
            },
            "required": [],
        },
    },
    {
        "name": "get_current_params",
        "description": "Returns the current c, vl_n, vl_w values.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
]


def get_tool_schemas(provider: str = "openai") -> List[Dict[str, Any]]:
    """Return tool schemas in the format expected by the given provider."""
    if provider == "anthropic":
        return [
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["parameters"],
            }
            for t in _TOOLS
        ]
    else:
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
            for t in _TOOLS
        ]


# backwards compat
TOOL_SCHEMAS = get_tool_schemas("anthropic")


# -- tool executor ---------------------------------------------------------

class ToolExecutor:
    """Executes tuning-agent tool calls against live MCTS state."""

    def __init__(
        self,
        tree: MCTSTree,
        pool: WorkerPool,
        event_store: EventStore,
        params: TuningParams,
        auto_apply: bool = False,
    ) -> None:
        self.tree = tree
        self.pool = pool
        self.event_store = event_store
        self.params = params
        self.auto_apply = auto_apply
        self._pending_adjustment: Optional[Dict[str, float]] = None

    def execute(self, tool_name: str, tool_input: Dict[str, Any]) -> Any:
        dispatch = {
            "get_tree_snapshot": self._get_tree_snapshot,
            "get_worker_status": self._get_worker_status,
            "get_tuning_metrics": self._get_tuning_metrics,
            "get_node_ucb_probe": self._get_node_ucb_probe,
            "get_events": self._get_events,
            "adjust_params": self._adjust_params,
            "get_current_params": self._get_current_params,
        }
        fn = dispatch.get(tool_name)
        if fn is None:
            return {"error": f"Unknown tool: {tool_name}"}
        return fn(tool_input)

    def _get_tree_snapshot(self, _: Dict) -> Dict:
        return self.tree.snapshot()

    def _get_worker_status(self, _: Dict) -> Dict:
        events = self.event_store.get_events()
        return {
            "workers": self.pool.snapshot(),
            "collision_count": self.pool.collision_count,
            "eval_count": self.pool.eval_count,
            "collision_rate": collision_rate(events, window=120),
        }

    def _get_tuning_metrics(self, _: Dict) -> Dict:
        events = self.event_store.get_events()
        p = self.params.get()
        return {
            "collision_rate": collision_rate(events, window=120),
            "spread_entropy": worker_spread_entropy(events, window=120),
            "reward_vs_visits": reward_vs_visits(self.tree),
            "ucb_breakdown": ucb_breakdown(self.tree, top_k=10, **p),
            "diagnostics": diagnose({
                "collision_rate": collision_rate(events, window=120),
                "spread_entropy": worker_spread_entropy(events, window=120),
                "tree": self.tree,
            }),
        }

    def _get_node_ucb_probe(self, inp: Dict) -> Dict:
        node_id = inp.get("node_id", "")
        try:
            parent = self.tree.get_node(node_id)
        except KeyError:
            return {"error": f"Node {node_id} not found"}
        children = self.tree.get_children(node_id)
        p = self.params.get()
        return {
            "node_id": node_id,
            "children": [ucb_components(ch, parent, **p) for ch in children],
        }

    def _get_events(self, inp: Dict) -> Dict:
        import time
        minutes = inp.get("last_n_minutes", 5)
        since = time.time() - minutes * 60
        events = self.event_store.get_events(since_t=since)
        return {
            "count": len(events),
            "events": [
                {
                    "t": e.t,
                    "worker_id": e.worker_id,
                    "event_type": e.event_type,
                    "node_id": e.node_id,
                    "meta": e.meta,
                }
                for e in events[-100:]  # cap at 100
            ],
        }

    def _adjust_params(self, inp: Dict) -> Dict:
        if self.auto_apply:
            result = self.params.update(
                c=inp.get("c"),
                vl_n=inp.get("vl_n"),
                vl_w=inp.get("vl_w"),
                event_store=self.event_store,
                source="tuning_agent",
            )
            return {"applied": True, **result}
        else:
            self._pending_adjustment = inp
            return {
                "applied": False,
                "pending": True,
                "message": "Adjustment queued for human approval.",
                "proposed": inp,
            }

    def _get_current_params(self, _: Dict) -> Dict:
        return self.params.get()

    @property
    def pending_adjustment(self) -> Optional[Dict[str, float]]:
        return self._pending_adjustment

    def approve_pending(self) -> Dict:
        if self._pending_adjustment is None:
            return {"error": "No pending adjustment"}
        result = self.params.update(
            c=self._pending_adjustment.get("c"),
            vl_n=self._pending_adjustment.get("vl_n"),
            vl_w=self._pending_adjustment.get("vl_w"),
            event_store=self.event_store,
            source="tuning_agent_approved",
        )
        self._pending_adjustment = None
        return {"applied": True, **result}

    def reject_pending(self) -> Dict:
        self._pending_adjustment = None
        return {"rejected": True}
