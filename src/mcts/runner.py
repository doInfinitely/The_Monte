"""Bounded MCTS runner — main loop calling the pipeline evaluator."""
from __future__ import annotations

import asyncio
import inspect
import logging
import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..core.config import settings
from .tree import MCTSTree, MCTSNode
from .ucb import select_child
from .parallel import (
    WorkerPool,
    WorkerState,
    apply_virtual_loss,
    release_virtual_loss,
    try_lock,
    unlock,
)

log = logging.getLogger(__name__)

# -- operator families for expansion --------------------------------------

OPERATOR_FAMILIES = [
    "tight_json",
    "evidence_first",
    "speed_policy",
    "detail_heavy",
    "minimal",
]


# -- LLM-based rewrite operator ------------------------------------------

_REWRITE_SYSTEM_PROMPT = """\
You are a prompt engineer specializing in optimizing system prompts for \
LLM-based Etsy listing generators.

You will receive a current system prompt and an operator directive. Your job \
is to rewrite the ENTIRE system prompt so that the operator's philosophy is \
woven throughout — not just appended. The result must read as a single, \
cohesive document.

Rules:
- Preserve the JSON output schema exactly (field names, constraints).
- Do NOT add markdown fences, commentary, or explanation around your output.
- Return ONLY the rewritten system prompt text."""

_OPERATOR_DESCRIPTIONS: Dict[str, str] = {
    "tight_json": (
        "Rewrite the prompt to emphasize minimal, strict JSON-only output. "
        "No commentary, no markdown. Keep all prose values (title, description) "
        "as concise and direct as possible. Minimize whitespace in output."
    ),
    "evidence_first": (
        "Rewrite the prompt to emphasize evidence-based reasoning. The listing "
        "must cite specific comparable sales data and prices to justify the "
        "recommended price. Tags should match keywords from top-performing comps."
    ),
    "speed_policy": (
        "Rewrite the prompt to maximize brevity and speed. Short titles (<80 chars), "
        "minimal descriptions (<100 words), simple single/two-word tags, bare-minimum "
        "materials. Prioritize speed over completeness."
    ),
    "detail_heavy": (
        "Rewrite the prompt to maximize detail and comprehensiveness. Descriptions "
        "should be 300-500 words covering precise identification, full condition "
        "assessment, estimated dimensions, specific materials, provenance, and "
        "styling suggestions. Use all 13 tags with long-tail phrases."
    ),
    "minimal": (
        "Rewrite the prompt to produce bare-minimum viable output. Extremely short "
        "title, 2-3 sentence description, broad high-volume tags, primary material "
        "only. Omit anything speculative."
    ),
}

# Lazy-initialized Anthropic client for rewrite calls
_rewrite_client = None


def _get_rewrite_client():
    global _rewrite_client
    if _rewrite_client is None:
        import anthropic
        _rewrite_client = anthropic.AsyncAnthropic()
    return _rewrite_client


async def _llm_expand_fn(parent_prompt: str, operator: str) -> str:
    """Call an LLM to rewrite the parent prompt according to the operator."""
    description = _OPERATOR_DESCRIPTIONS.get(
        operator,
        f"Rewrite the prompt to incorporate the '{operator}' strategy throughout.",
    )
    client = _get_rewrite_client()
    response = await client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=2048,
        system=_REWRITE_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": (
                    f"## Current system prompt\n\n{parent_prompt}\n\n"
                    f"## Operator: {operator}\n\n{description}"
                ),
            }
        ],
    )
    return response.content[0].text


async def _default_expand_fn(parent_prompt: str, operator: str) -> str:
    """Rewrite via LLM; fall back to static append if unavailable."""
    try:
        return await _llm_expand_fn(parent_prompt, operator)
    except Exception as exc:
        log.warning("LLM rewrite failed (%s), falling back to static append", exc)
        return _static_expand_fn(parent_prompt, operator)


def _static_expand_fn(parent_prompt: str, operator: str) -> str:
    """Legacy static-suffix expansion used as fallback."""
    _STATIC_SUFFIXES: Dict[str, str] = {
        "tight_json": (
            "\n\n## Operator: tight_json\n"
            "Output ONLY the raw JSON object. No markdown fences, no commentary, "
            "no explanations before or after. Every field must be present. "
            "Keep prose values (title, description) concise and direct. "
            "Minimize whitespace in output."
        ),
        "evidence_first": (
            "\n\n## Operator: evidence_first\n"
            "Before generating the listing, internally review the comparable sales data. "
            "Cite specific comp prices and titles to justify your recommended price in "
            "the description. In the description, reference at least 2 comparable sales "
            "with their sold prices. Tags should match keywords found in top-performing comps."
        ),
        "speed_policy": (
            "\n\n## Operator: speed_policy\n"
            "Be maximally concise. Title: under 80 characters. Description: under 100 words. "
            "Tags: single-word or two-word phrases only. Materials: list only what is clearly "
            "visible. Flaws: one sentence max. Skip category_hints if uncertain. "
            "Prioritize speed and brevity over completeness."
        ),
        "detail_heavy": (
            "\n\n## Operator: detail_heavy\n"
            "Provide comprehensive detail. Description should be 300-500 words covering: "
            "precise item identification, condition assessment (note every visible flaw, "
            "scratch, patina, wear pattern), estimated dimensions, materials with specificity "
            "(e.g., 'hand-thrown stoneware with ash glaze' not just 'ceramic'), "
            "provenance or era if determinable, and styling suggestions for the buyer. "
            "Use all 13 tags with highly specific long-tail phrases."
        ),
        "minimal": (
            "\n\n## Operator: minimal\n"
            "Bare minimum fields. Title: item name + one key attribute. "
            "Description: 2-3 sentences only — what it is, condition, price justification. "
            "Tags: use broad, high-volume search terms. "
            "Materials: only the primary material. Flaws: 'None observed' if clean. "
            "Omit anything speculative."
        ),
    }
    suffix = _STATIC_SUFFIXES.get(operator, f"\n\n## Operator: {operator}")
    return parent_prompt + suffix


# -- config ----------------------------------------------------------------

@dataclass
class MCTSConfig:
    budget_usd: float = settings.mcts_budget_usd
    max_variants: int = settings.mcts_max_variants
    c: float = settings.ucb_c
    vl_n: float = settings.vl_n
    vl_w: float = settings.vl_w
    num_workers: int = 4
    # progressive widening: |children| <= k * N^alpha
    pw_k: float = 2.0
    pw_alpha: float = 0.5
    # cost per evaluation in USD (for budget tracking)
    cost_per_eval_usd: float = 0.02
    # operator families
    operators: List[str] = field(default_factory=lambda: list(OPERATOR_FAMILIES))


# -- result ----------------------------------------------------------------

@dataclass
class MCTSResult:
    best_prompt: str = ""
    best_reward: float = 0.0
    best_node_id: str = ""
    total_evals: int = 0
    total_cost_usd: float = 0.0
    variant_stats: List[Dict[str, Any]] = field(default_factory=list)


# -- runner ----------------------------------------------------------------

class MCTSRunner:
    """Bounded MCTS runner with budget cap and progressive widening."""

    def __init__(
        self,
        config: MCTSConfig,
        evaluate_fn: Optional[Callable] = None,
        expand_fn: Optional[Callable] = None,
        event_store: Any = None,
        tuning_params: Any = None,
    ) -> None:
        self.cfg = config
        self.tree = MCTSTree()
        self.pool = WorkerPool(config.num_workers)
        self.evaluate_fn = evaluate_fn or self._default_evaluate
        self.expand_fn = expand_fn or _default_expand_fn
        self.event_store = event_store
        self.tuning_params = tuning_params
        self.total_cost_usd: float = 0.0
        self.total_evals: int = 0
        self._stop = False

    # -- public API --------------------------------------------------------

    async def run(self, root_prompt: str) -> MCTSResult:
        """Execute the MCTS loop until budget or variant cap is reached."""
        self.tree.add_node(root_prompt, operator="root", node_id="root")
        # initial expansion from root
        await self._expand_node("root")

        while not self._should_stop():
            # pick any idle worker
            worker = self._pick_idle_worker()
            if worker is None:
                await asyncio.sleep(0.01)
                continue
            await self._worker_iteration(worker.worker_id)

        return self._build_result()

    def stop(self) -> None:
        self._stop = True

    # -- single worker iteration -------------------------------------------

    async def _worker_iteration(self, worker_id: str) -> None:
        worker = self.pool.get_worker(worker_id)

        # 1. SELECT
        worker.set_state(WorkerState.SELECTING)
        path = self._select_path()
        worker.current_path = path
        leaf_id = path[-1]
        self._log_event(worker_id, "SELECT_PATH", leaf_id, path=path)

        # 2. APPLY VIRTUAL LOSS
        apply_virtual_loss(self.tree, path)
        self._log_event(worker_id, "APPLY_VL", leaf_id, path=path)

        # 3. TRY LOCK
        leaf = self.tree.get_node(leaf_id)
        worker.set_state(WorkerState.WAITING_FOR_LOCK)
        self._log_event(worker_id, "LOCK_ATTEMPT", leaf_id)

        if not try_lock(leaf, worker_id):
            self.pool.record_collision()
            release_virtual_loss(self.tree, path)
            self._log_event(worker_id, "RELEASE_VL", leaf_id, path=path)
            worker.set_state(WorkerState.IDLE)
            return

        worker.locked_leaf = leaf_id

        # 4. EVALUATE
        worker.set_state(WorkerState.EVALUATING)
        batch_id = str(uuid.uuid4())[:8]
        worker.current_batch_id = batch_id
        self._log_event(worker_id, "EVAL_START", leaf_id, meta={"batch_id": batch_id})

        t0 = time.time()
        reward = await self.evaluate_fn(leaf.prompt_text)
        duration = time.time() - t0

        self.total_evals += 1
        self.total_cost_usd += self.cfg.cost_per_eval_usd
        self.pool.record_eval()
        self._log_event(
            worker_id, "EVAL_END", leaf_id,
            meta={"batch_id": batch_id, "reward": reward, "duration": duration},
        )

        # 5. BACKPROP
        worker.set_state(WorkerState.BACKPROP)
        self._backprop(path, reward)
        self._log_event(worker_id, "BACKPROP_DONE", leaf_id, meta={"reward": reward})

        # 6. EXPAND (progressive widening)
        if self._should_expand(leaf):
            await self._expand_node(leaf_id)

        # 7. UNLOCK + RELEASE VL
        unlock(leaf, worker_id)
        release_virtual_loss(self.tree, path)
        self._log_event(worker_id, "RELEASE_VL", leaf_id, path=path)

        worker.locked_leaf = None
        worker.current_path = []
        worker.current_batch_id = None
        worker.set_state(WorkerState.IDLE)

    # -- live UCB params ---------------------------------------------------

    def _ucb_params(self) -> tuple:
        """Return (c, vl_n, vl_w) from TuningParams if wired, else from config."""
        if self.tuning_params is not None:
            p = self.tuning_params.get()
            return p["c"], p["vl_n"], p["vl_w"]
        return self.cfg.c, self.cfg.vl_n, self.cfg.vl_w

    # -- selection ---------------------------------------------------------

    def _select_path(self) -> List[str]:
        """Walk from root selecting children by UCB until a leaf is reached."""
        c, vl_n, vl_w = self._ucb_params()
        path = [self.tree.root_id]
        node_id = self.tree.root_id
        while True:
            children = self.tree.get_children(node_id)
            if not children:
                break
            chosen = select_child(
                self.tree.get_node(node_id),
                children,
                c,
                vl_n,
                vl_w,
            )
            if chosen is None:
                break
            path.append(chosen.node_id)
            node_id = chosen.node_id
        return path

    # -- backpropagation ---------------------------------------------------

    def _backprop(self, path: List[str], reward: float) -> None:
        for nid in path:
            node = self.tree.get_node(nid)
            node.N += 1
            node.W += reward

    # -- expansion ---------------------------------------------------------

    def _should_expand(self, node: MCTSNode) -> bool:
        """Progressive widening: |children| <= k * N^alpha."""
        max_children = self.cfg.pw_k * math.pow(max(node.N, 1), self.cfg.pw_alpha)
        return len(node.children) < max_children

    async def _expand_node(self, node_id: str) -> None:
        parent = self.tree.get_node(node_id)
        existing_ops = set()
        for cid in parent.children:
            existing_ops.add(self.tree.get_node(cid).created_by_operator)

        for op in self.cfg.operators:
            if op in existing_ops:
                continue
            max_children = self.cfg.pw_k * math.pow(max(parent.N, 1), self.cfg.pw_alpha)
            if len(parent.children) >= max_children:
                break
            result = self.expand_fn(parent.prompt_text, op)
            if inspect.isawaitable(result):
                prompt = await result
            else:
                prompt = result
            child = self.tree.add_node(prompt, parent_id=node_id, operator=op)
            self._log_event("system", "EXPAND", child.node_id, meta={"operator": op})

    # -- budget / stop condition -------------------------------------------

    def _should_stop(self) -> bool:
        if self._stop:
            return True
        if self.total_cost_usd >= self.cfg.budget_usd:
            return True
        # Count evaluated nodes (N > 0), not total tree size, so
        # unexpanded children don't prematurely end the run.
        evaluated = sum(1 for n in self.tree.nodes.values() if n.N > 0)
        if evaluated >= self.cfg.max_variants:
            return True
        return False

    # -- helpers -----------------------------------------------------------

    def _pick_idle_worker(self):
        for w in self.pool.workers.values():
            if w.state == WorkerState.IDLE:
                return w
        return None

    def _build_result(self) -> MCTSResult:
        best_node: Optional[MCTSNode] = None
        best_q = -math.inf
        stats = []
        for n in self.tree.nodes.values():
            if n.N > 0:
                stats.append({
                    "node_id": n.node_id,
                    "operator": n.created_by_operator,
                    "N": n.N,
                    "Q": n.Q,
                    "depth": n.depth,
                })
                if n.Q > best_q:
                    best_q = n.Q
                    best_node = n
        return MCTSResult(
            best_prompt=best_node.prompt_text if best_node else "",
            best_reward=best_q if best_node else 0.0,
            best_node_id=best_node.node_id if best_node else "",
            total_evals=self.total_evals,
            total_cost_usd=self.total_cost_usd,
            variant_stats=stats,
        )

    @staticmethod
    async def _default_evaluate(prompt_text: str) -> float:
        """Placeholder evaluator returning a hash-based pseudo-reward."""
        h = hash(prompt_text) % 1000
        return h / 1000.0

    def _log_event(
        self,
        worker_id: str,
        event_type: str,
        node_id: str,
        path: Optional[List[str]] = None,
        meta: Optional[Dict] = None,
    ) -> None:
        if self.event_store is None:
            return
        self.event_store.log_event(
            worker_id=worker_id,
            event_type=event_type,
            node_id=node_id,
            path=path or [],
            meta=meta or {},
        )
