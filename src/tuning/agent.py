"""Tuning agent — LLM-based automatic parameter adjuster."""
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
from .tools import get_tool_schemas, ToolExecutor

log = logging.getLogger(__name__)


class TuningAgent:
    """Periodically analyses MCTS state and recommends parameter changes.

    Uses the Anthropic Claude API with tool_use to read metrics and propose
    adjustments.  Runs on a configurable interval (default 60s) or on-demand.
    """

    # default models per provider
    _DEFAULT_MODELS = {
        "anthropic": "claude-sonnet-4-20250514",
        "openai": "gpt-4o",
    }

    def __init__(
        self,
        tree: MCTSTree,
        pool: WorkerPool,
        event_store: EventStore,
        params: TuningParams,
        *,
        auto_apply: bool = False,
        interval_seconds: float = 60.0,
        provider: str = "openai",
        model: Optional[str] = None,
        max_tool_rounds: int = 5,
    ) -> None:
        self.executor = ToolExecutor(tree, pool, event_store, params, auto_apply)
        self.interval = interval_seconds
        self.provider = provider
        self.model = model or self._DEFAULT_MODELS.get(provider, "gpt-4o")
        self.max_tool_rounds = max_tool_rounds
        self._running = False
        self._last_result: Optional[Dict[str, Any]] = None
        self._client = None  # lazy init

    # -- lazy client -------------------------------------------------------

    def _get_client(self):
        if self._client is None:
            if self.provider == "anthropic":
                import anthropic
                self._client = anthropic.Anthropic()
            else:
                import openai
                self._client = openai.OpenAI()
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
        if self.provider == "anthropic":
            return await self._run_once_anthropic()
        else:
            return await self._run_once_openai()

    async def _run_once_anthropic(self) -> Dict[str, Any]:
        client = self._get_client()
        tools = get_tool_schemas("anthropic")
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
                tools=tools,
                messages=messages,
            )

            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if not tool_uses:
                text = "".join(
                    b.text for b in response.content if hasattr(b, "text")
                )
                return self._parse_response(text)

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

    async def _run_once_openai(self) -> Dict[str, Any]:
        client = self._get_client()
        tools = get_tool_schemas("openai")
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": TUNING_AGENT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Analyse the current MCTS search state and recommend parameter "
                    "adjustments if needed. Use tools to gather data, then respond "
                    "with your diagnosis and recommendation JSON."
                ),
            },
        ]

        for _ in range(self.max_tool_rounds):
            response = client.chat.completions.create(
                model=self.model,
                max_tokens=1024,
                tools=tools,
                messages=messages,
            )

            choice = response.choices[0]
            tool_calls = choice.message.tool_calls
            if not tool_calls:
                return self._parse_response(choice.message.content or "")

            messages.append(choice.message)
            for tc in tool_calls:
                args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                result = self.executor.execute(tc.function.name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, default=str),
                })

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
