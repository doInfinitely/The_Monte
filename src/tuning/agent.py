"""Tuning agent — LLM-based automatic parameter adjuster using Claude API."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional

from ..mcts.tree import MCTSTree
from ..mcts.parallel import WorkerPool
from ..mcts.events import EventStore
from ..viz.params import TuningParams
from .system_prompt import TUNING_AGENT_SYSTEM_PROMPT
from .tools import TOOL_SCHEMAS, ToolExecutor

log = logging.getLogger(__name__)


class TuningAgent:
    """Periodically analyses MCTS state and recommends parameter changes.

    Uses the Anthropic Claude API with tool_use to read metrics and propose
    adjustments.  Runs on a configurable interval (default 60s) or on-demand.
    """

    def __init__(
        self,
        tree: MCTSTree,
        pool: WorkerPool,
        event_store: EventStore,
        params: TuningParams,
        *,
        auto_apply: bool = False,
        interval_seconds: float = 60.0,
        model: str = "claude-sonnet-4-20250514",
        max_tool_rounds: int = 5,
    ) -> None:
        self.executor = ToolExecutor(tree, pool, event_store, params, auto_apply)
        self.interval = interval_seconds
        self.model = model
        self.max_tool_rounds = max_tool_rounds
        self._running = False
        self._last_result: Optional[Dict[str, Any]] = None
        self._client = None  # lazy init

    # -- lazy Anthropic client ---------------------------------------------

    def _get_client(self):
        if self._client is None:
            try:
                import anthropic
                self._client = anthropic.Anthropic()
            except ImportError:
                raise RuntimeError(
                    "anthropic SDK is required: pip install anthropic"
                )
        return self._client

    # -- public API --------------------------------------------------------

    async def run_loop(self) -> None:
        """Background loop that periodically runs the agent."""
        self._running = True
        while self._running:
            try:
                result = await self.run_once()
                self._last_result = result
                log.info("Tuning agent result: %s", result.get("diagnosis", ""))
            except Exception as exc:
                log.exception("Tuning agent error: %s", exc)
            await asyncio.sleep(self.interval)

    def stop(self) -> None:
        self._running = False

    async def run_once(self) -> Dict[str, Any]:
        """Single agent invocation: gather metrics → diagnose → recommend."""
        client = self._get_client()

        messages: List[Dict[str, Any]] = [
            {
                "role": "user",
                "content": (
                    "Analyse the current MCTS search state and recommend parameter "
                    "adjustments if needed. Use tools to gather data, then respond "
                    "with your diagnosis and recommendation JSON."
                ),
            }
        ]

        for _ in range(self.max_tool_rounds):
            response = client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=TUNING_AGENT_SYSTEM_PROMPT,
                tools=TOOL_SCHEMAS,
                messages=messages,
            )

            # check for tool use
            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if not tool_uses:
                # final text response
                text = "".join(
                    b.text for b in response.content if hasattr(b, "text")
                )
                return self._parse_response(text)

            # execute tools and build result message
            tool_results = []
            for tu in tool_uses:
                result = self.executor.execute(tu.name, tu.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu.id,
                    "content": json.dumps(result, default=str),
                })

            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})

        return {"diagnosis": "max tool rounds reached", "issues": [], "recommendation": {}}

    @property
    def last_result(self) -> Optional[Dict[str, Any]]:
        return self._last_result

    @property
    def pending_adjustment(self):
        return self.executor.pending_adjustment

    def approve_pending(self) -> Dict:
        return self.executor.approve_pending()

    def reject_pending(self) -> Dict:
        return self.executor.reject_pending()

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _parse_response(text: str) -> Dict[str, Any]:
        """Try to parse JSON from the agent's text response."""
        try:
            # find JSON block
            start = text.index("{")
            end = text.rindex("}") + 1
            return json.loads(text[start:end])
        except (ValueError, json.JSONDecodeError):
            return {
                "diagnosis": text.strip(),
                "issues": [],
                "recommendation": {},
                "reasoning": text.strip(),
            }
