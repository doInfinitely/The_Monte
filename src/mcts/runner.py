"""Bounded MCTS runner — main loop with pluggable evaluator and expand functions."""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import math
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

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

# -- LLM-based rewrite operator ------------------------------------------

_REWRITE_SYSTEM_PROMPT = """\
You are a writing style editor. You will receive an essay. Rewrite it \
to say the same things but with different stylistic choices: sentence \
structure, word choice, paragraph rhythm, use of rhetorical devices, \
level of formality, and so on.

Preserve ALL substantive content, arguments, and technical details.
Change ONLY the style — how things are said, not what is said.

Try something meaningfully different from the input: if the input is \
formal, try being more conversational (or vice versa). If it uses long \
sentences, try shorter ones. If it's hedging, try being more direct.

Return ONLY the rewritten essay, no commentary."""

_rewrite_client = None
_rewrite_provider: str = "openai"


def set_rewrite_provider(provider: str) -> None:
    """Set the provider for prompt rewriting: 'openai' or 'anthropic'."""
    global _rewrite_provider, _rewrite_client
    _rewrite_provider = provider
    _rewrite_client = None  # reset cached client


def _get_rewrite_client():
    global _rewrite_client
    if _rewrite_client is None:
        if _rewrite_provider == "anthropic":
            import anthropic
            _rewrite_client = anthropic.AsyncAnthropic()
        else:
            import openai
            _rewrite_client = openai.AsyncOpenAI()
    return _rewrite_client


async def _llm_expand_fn(parent_prompt: str) -> str:
    """Call an LLM with high temperature to produce a diverse prompt variant."""
    client = _get_rewrite_client()
    if _rewrite_provider == "anthropic":
        response = await client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=2048,
            temperature=1.0,
            system=_REWRITE_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": parent_prompt}],
        )
        return response.content[0].text
    else:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            max_tokens=2048,
            temperature=1.0,
            messages=[
                {"role": "system", "content": _REWRITE_SYSTEM_PROMPT},
                {"role": "user", "content": parent_prompt},
            ],
        )
        return response.choices[0].message.content


async def _default_expand_fn(parent_prompt: str) -> str:
    """Rewrite via LLM; fall back to identity if unavailable."""
    try:
        return await _llm_expand_fn(parent_prompt)
    except Exception as exc:
        log.warning("LLM rewrite failed (%s), returning parent prompt", exc)
        return parent_prompt


# -- config ----------------------------------------------------------------

@dataclass
class MCTSConfig:
    budget_usd: float = 100.0
    max_variants: int = 15
    c: float = 1.25
    vl_n: float = 1.0
    vl_w: float = 1.0
    num_workers: int = 4
    # progressive widening: |children| <= k * N^alpha
    pw_k: float = 2.0
    pw_alpha: float = 0.5
    # how many rewrites to generate per expansion
    expand_batch: int = 1
    # cost per evaluation in USD (for budget tracking)
    cost_per_eval_usd: float = 0.02
    # auto-checkpoint every N evaluations (0 = disabled)
    checkpoint_every: int = 25
    checkpoint_path: str = "results/mcts/tree_checkpoint.json"
    # maximum tree depth (prevents degenerate chains)
    max_depth: int = 12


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
        self._last_checkpoint_evals: int = 0

    # -- public API --------------------------------------------------------

    async def run(self, root_prompt: str, resume: bool = False) -> MCTSResult:
        """Execute the MCTS loop until budget or variant cap is reached."""
        if not resume:
            self.tree.add_node(root_prompt, operator="root", node_id="root")
            self._log_event("system", "EXPAND", "root",
                            meta={"prompt_text": root_prompt})
            # initial expansion from root
            await self._expand_node("root")
        else:
            # resuming from checkpoint — tree already loaded
            self.total_evals = sum(1 for n in self.tree.nodes.values() if n.N > 0)
            self.total_cost_usd = self.total_evals * self.cfg.cost_per_eval_usd

        self._pending: set[asyncio.Task] = set()

        while not self._should_stop():
            # dispatch all idle workers
            while (worker := self._pick_idle_worker()) is not None:
                worker.set_state(WorkerState.SELECTING)
                task = asyncio.create_task(
                    self._worker_iteration(worker.worker_id))
                self._pending.add(task)

            # yield control so tasks run; wait for at least one to finish
            if self._pending:
                done, self._pending = await asyncio.wait(
                    self._pending, return_when=asyncio.FIRST_COMPLETED)
            else:
                await asyncio.sleep(0.01)

        # cancel in-flight workers on stop
        for task in self._pending:
            task.cancel()
        if self._pending:
            await asyncio.gather(*self._pending, return_exceptions=True)
        self._pending = set()

        # final checkpoint on exit
        self._last_checkpoint_evals = 0  # force save
        self._maybe_checkpoint()

        return self._build_result()

    def stop(self) -> None:
        self._stop = True
        for task in getattr(self, '_pending', ()):
            task.cancel()

    def collect_result(self) -> MCTSResult:
        """Build result from current tree state (works after interruption)."""
        return self._build_result()

    # -- single worker iteration -------------------------------------------

    async def _worker_iteration(self, worker_id: str) -> None:
        worker = self.pool.get_worker(worker_id)
        path = []
        leaf_id = None
        locked = False

        try:
            # 1. SELECT
            worker.set_state(WorkerState.SELECTING)
            path = self._select_path()
            worker.current_path = path
            leaf_id = path[-1]

            # 2. APPLY VIRTUAL LOSS
            apply_virtual_loss(self.tree, path)

            # 3. TRY LOCK
            leaf = self.tree.get_node(leaf_id)
            worker.set_state(WorkerState.WAITING_FOR_LOCK)

            if not try_lock(leaf, worker_id):
                self.pool.record_collision()
                release_virtual_loss(self.tree, path)
                worker.set_state(WorkerState.IDLE)
                await asyncio.sleep(0.05)
                return

            locked = True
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

            # 5b. AUTO-CHECKPOINT
            self._maybe_checkpoint()

            # 6. EXPAND (progressive widening)
            if self._should_expand(leaf):
                await self._expand_node(leaf_id)

            # 7. UNLOCK + RELEASE VL
            unlock(leaf, worker_id)
            locked = False
            release_virtual_loss(self.tree, path)

        except asyncio.CancelledError:
            raise
        finally:
            # always clean up on cancel or error
            if locked and leaf_id:
                try:
                    leaf = self.tree.get_node(leaf_id)
                    unlock(leaf, worker_id)
                except Exception:
                    pass
            if path:
                release_virtual_loss(self.tree, path)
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
        """Progressive widening: |children| <= k * N^alpha, capped by max_depth."""
        if node.depth >= self.cfg.max_depth:
            return False
        max_children = self.cfg.pw_k * math.pow(max(node.N, 1), self.cfg.pw_alpha)
        return len(node.children) < max_children

    async def _expand_node(self, node_id: str) -> None:
        parent = self.tree.get_node(node_id)
        max_children = self.cfg.pw_k * math.pow(max(parent.N, 1), self.cfg.pw_alpha)
        slots = int(max_children) - len(parent.children)
        if slots <= 0:
            return
        count = min(slots, self.cfg.expand_batch)
        for _ in range(count):
            result = self.expand_fn(parent.prompt_text)
            if inspect.isawaitable(result):
                prompt = await result
            else:
                prompt = result
            child = self.tree.add_node(prompt, parent_id=node_id, operator="rewrite")
            self._log_event("system", "EXPAND", child.node_id,
                            meta={"prompt_text": prompt})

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

    def _maybe_checkpoint(self) -> None:
        """Save tree checkpoint if enough evaluations have passed."""
        if self.cfg.checkpoint_every <= 0:
            return
        since = self.total_evals - self._last_checkpoint_evals
        if since >= self.cfg.checkpoint_every:
            self._last_checkpoint_evals = self.total_evals
            try:
                p = Path(self.cfg.checkpoint_path)
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.tree.snapshot()), encoding="utf-8")
                tmp.replace(p)
                log.info("Checkpoint saved (%d nodes, %d evals)", self.tree.node_count(), self.total_evals)
            except Exception:
                log.exception("Failed to write checkpoint")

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
