"""MCTS writing-style optimizer using StyleDistance embeddings.

Searches over essay variants to find the version that best matches
a target author's writing style, as measured by content-independent
style embeddings.

Usage::

    python -m scripts.style_run \
        --corpus reddit_history.json \
        --essay draft.md \
        --budget 5.0 \
        --max_variants 20
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from src.mcts.runner import MCTSRunner, MCTSConfig, set_rewrite_provider
from src.mcts.events import EventStore
from src.mcts.reward import (
    StyleProfile,
    build_style_profile,
    compute_style_reward,
    compute_style_reward_async,
)
from src.tuning.agent import TuningAgent
from src.viz.server import configure as viz_configure, router as viz_router, broadcast_loop
from src.viz.params import TuningParams

log = logging.getLogger(__name__)


def _load_corpus(path: str) -> list[str]:
    """Load author texts from a Reddit history JSON or directory of files."""
    p = Path(path)

    if p.suffix == ".json":
        with open(p) as f:
            data = json.load(f)

        texts = []
        seen = set()
        for post in data.get("posts", data if isinstance(data, list) else []):
            text = post.get("selftext", "").strip()
            if len(text) < 100:
                continue
            key = text[:200]
            if key in seen:
                continue
            seen.add(key)
            texts.append(text)
        return texts

    elif p.is_dir():
        texts = []
        for fp in sorted(p.glob("*.md")) + sorted(p.glob("*.txt")):
            text = fp.read_text(encoding="utf-8").strip()
            if len(text) >= 100:
                texts.append(text)
        return texts

    else:
        return [p.read_text(encoding="utf-8").strip()]


# ── Expand function ─────────────────────────────────────────────────────

_REWRITE_SYSTEM = """\
You are a writing style editor. You will receive an essay. Rewrite it
to say the same things but with different stylistic choices: sentence
structure, word choice, paragraph rhythm, use of rhetorical devices,
level of formality, and so on.

Preserve ALL substantive content, arguments, and technical details.
Change ONLY the style — how things are said, not what is said.

Try something meaningfully different from the input: if the input is
formal, try being more conversational (or vice versa). If it uses long
sentences, try shorter ones. If it's hedging, try being more direct.

Return ONLY the rewritten essay, no commentary."""


async def _style_expand_fn(parent_text: str) -> str:
    """Rewrite an essay with different stylistic choices."""
    try:
        import anthropic
        client = anthropic.AsyncAnthropic()
        response = await client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=4096,
            temperature=1.0,
            system=_REWRITE_SYSTEM,
            messages=[{"role": "user", "content": parent_text}],
        )
        return response.content[0].text
    except Exception as exc:
        log.warning("Style rewrite failed (%s), returning parent", exc)
        return parent_text


def _start_server(app: FastAPI, port: int) -> None:
    """Run uvicorn in a background thread."""
    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    log.info("Dashboard available at http://127.0.0.1:%d/viz/", port)


# ── Main ─────────────────────────────────────────────────────────────────

async def _main(args: argparse.Namespace) -> None:
    # 1. Load author corpus
    print("Loading corpus...")
    corpus = _load_corpus(args.corpus)
    if not corpus:
        print(f"ERROR: No usable texts found in {args.corpus}")
        return
    print(f"  {len(corpus)} texts loaded")

    # 2. Build style profile (downloads StyleDistance model on first run)
    print("Building style profile (this downloads the model on first run)...")
    profile = build_style_profile(corpus)
    print(f"  Profile ready: {profile.n_chunks} chunks from {profile.n_texts} texts")

    # 3. Load essay
    essay_path = Path(args.essay)
    root_text = essay_path.read_text(encoding="utf-8").strip()
    print(f"Essay loaded: {essay_path.name} ({len(root_text)} chars)")

    # Score the original essay for reference
    baseline_score = compute_style_reward(root_text, profile)
    print(f"Baseline style score: {baseline_score:.4f}")

    # 4. Build evaluator
    async def evaluate(text: str) -> float:
        return await compute_style_reward_async(text, profile)

    # 5. Configure MCTS
    os.makedirs("results/style_mcts", exist_ok=True)
    event_store = EventStore(db_path="results/style_mcts/events.db")

    set_rewrite_provider(args.rewrite_provider)

    params = TuningParams()
    cfg = MCTSConfig(
        budget_usd=args.budget,
        max_variants=args.max_variants,
        num_workers=args.workers,
        cost_per_eval_usd=args.cost_per_eval,
        expand_batch=1,
        max_depth=args.max_depth,
        checkpoint_path="results/style_mcts/tree_checkpoint.json",
        checkpoint_every=5,
    )

    runner = MCTSRunner(
        config=cfg,
        evaluate_fn=evaluate,
        expand_fn=_style_expand_fn,
        event_store=event_store,
        tuning_params=params,
    )

    # 6. Create tuning agent
    tuning_agent = TuningAgent(
        tree=runner.tree,
        pool=runner.pool,
        event_store=event_store,
        params=params,
        auto_apply=args.auto_tune,
        interval_seconds=args.tune_interval,
        provider=args.tuning_provider,
    )

    # 7. Wire up visualization dashboard
    viz_configure(runner.tree, runner.pool, event_store, params, tuning_agent, runner)

    # 8. Start FastAPI server in background thread
    app = FastAPI(title="MCTS Style Optimizer")
    app.include_router(viz_router)
    _start_server(app, args.port)

    # 9. Start tuning agent + WS broadcast in background
    tuning_task = asyncio.create_task(tuning_agent.run_loop())
    ws_task = asyncio.create_task(broadcast_loop())
    print(f"Tuning agent: interval={args.tune_interval}s, auto_apply={args.auto_tune}")

    # 10. Run MCTS
    print(f"\nStarting style MCTS:")
    print(f"  Budget: ${cfg.budget_usd}")
    print(f"  Max variants: {cfg.max_variants}")
    print(f"  Workers: {cfg.num_workers}")
    print(f"  Max depth: {cfg.max_depth}")
    print(f"  Dashboard: http://127.0.0.1:{args.port}/viz/")
    print("Press Ctrl+C to stop early.\n")

    loop = asyncio.get_running_loop()
    interrupted = False

    def _on_sigint():
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            print("\nStopping gracefully...")
            runner.stop()

    loop.add_signal_handler(signal.SIGINT, _on_sigint)
    loop.add_signal_handler(signal.SIGTERM, _on_sigint)

    await runner.run(root_text)

    # Stop tuning agent + WS broadcast
    tuning_agent.stop()
    tuning_task.cancel()
    ws_task.cancel()
    for t in (tuning_task, ws_task):
        try:
            await t
        except asyncio.CancelledError:
            pass

    # 11. Results
    result = runner.collect_result()

    if result.best_prompt:
        out_path = Path("results/style_mcts/best_variant.md")
        out_path.write_text(result.best_prompt, encoding="utf-8")

    report = {
        "status": "interrupted" if interrupted else "completed",
        "baseline_score": baseline_score,
        "best_node_id": result.best_node_id,
        "best_reward": result.best_reward,
        "improvement": result.best_reward - baseline_score,
        "total_evals": result.total_evals,
        "total_cost_usd": result.total_cost_usd,
        "corpus_size": len(corpus),
        "essay_source": str(essay_path),
    }
    with open("results/style_mcts/report.json", "w") as f:
        json.dump(report, f, indent=2)

    # Save all variants ranked by Q
    ranked = sorted(
        [n for n in runner.tree.nodes.values() if n.N > 0],
        key=lambda n: n.Q,
        reverse=True,
    )
    variants_dir = Path("results/style_mcts/variants")
    variants_dir.mkdir(exist_ok=True)
    for i, node in enumerate(ranked):
        vp = variants_dir / f"rank_{i:02d}_Q{node.Q:.3f}_{node.node_id[:8]}.md"
        vp.write_text(node.prompt_text, encoding="utf-8")

    print(f"\n{'=' * 50}")
    print(f"{'Interrupted' if interrupted else 'Complete'}")
    print(f"Baseline:      {baseline_score:.4f}")
    print(f"Best reward:   {result.best_reward:.4f}")
    print(f"Improvement:   {result.best_reward - baseline_score:+.4f}")
    print(f"Total evals:   {result.total_evals}")
    print(f"Total cost:    ${result.total_cost_usd:.2f}")
    print(f"Best variant:  results/style_mcts/best_variant.md")
    print(f"All variants:  results/style_mcts/variants/")

    if not interrupted:
        print(f"\nDashboard still live at http://127.0.0.1:{args.port}/viz/")
        print("Press Ctrl+C to exit.")
        try:
            while True:
                await asyncio.sleep(1)
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass

    event_store.close()


def main():
    ap = argparse.ArgumentParser(description="MCTS writing-style optimizer")
    ap.add_argument("--corpus", required=True,
                    help="Author corpus (Reddit JSON, dir of .md/.txt, or single file)")
    ap.add_argument("--essay", required=True,
                    help="Essay to style-optimize")
    ap.add_argument("--budget", type=float, default=5.0,
                    help="Budget in USD (default: 5.0)")
    ap.add_argument("--max_variants", type=int, default=20,
                    help="Max variants to explore (default: 20)")
    ap.add_argument("--workers", type=int, default=2,
                    help="Parallel workers (default: 2)")
    ap.add_argument("--max_depth", type=int, default=6,
                    help="Max tree depth (default: 6)")
    ap.add_argument("--cost_per_eval", type=float, default=0.01,
                    help="Estimated cost per evaluation in USD")
    ap.add_argument("--port", type=int, default=8000,
                    help="Dashboard port (default: 8000)")
    ap.add_argument("--auto_tune", action="store_true",
                    help="Auto-apply tuning agent recommendations")
    ap.add_argument("--tune_interval", type=float, default=60.0,
                    help="Tuning agent interval in seconds")
    ap.add_argument("--tuning_provider", choices=["openai", "anthropic"],
                    default="anthropic", help="LLM provider for tuning agent")
    ap.add_argument("--rewrite_provider", choices=["openai", "anthropic"],
                    default="anthropic", help="LLM provider for rewriting")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_main(args))
    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()


if __name__ == "__main__":
    main()
