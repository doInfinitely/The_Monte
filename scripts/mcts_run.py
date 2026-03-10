"""Full MCTS prompt-optimization runner.

Usage::

    python -m scripts.mcts_run --ref samples/ref_25/ --budget 50.0 --max_variants 15 --port 8000
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import json
import logging
import os
import random
import signal
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from src.mcts.runner import MCTSRunner, MCTSConfig
from src.mcts.events import EventStore
from src.mcts.reward import compute_reward
from src.pipeline.orchestrator import run_flow_with_prompt
from src.tuning.agent import TuningAgent
from src.viz.server import configure as viz_configure, router as viz_router
from src.viz.params import TuningParams

log = logging.getLogger(__name__)

ROOT_PROMPT_PATH = Path(__file__).resolve().parent.parent / "src" / "mcts" / "root_prompt.txt"
DEFAULT_EVENTS_DB = "results/mcts/events.db"


def _collect_images(ref_dir: str) -> list[str]:
    """Glob the reference directory for image files."""
    patterns = ["*.jpg", "*.jpeg", "*.png", "*.webp", "*.gif"]
    images: list[str] = []
    for pat in patterns:
        images.extend(glob.glob(os.path.join(ref_dir, pat)))
        images.extend(glob.glob(os.path.join(ref_dir, "**", pat), recursive=True))
    # deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for p in images:
        real = os.path.realpath(p)
        if real not in seen:
            seen.add(real)
            unique.append(p)
    return sorted(unique)


def _build_evaluator(ref_images: list[str]):
    """Return an async evaluate_fn that picks a random ref image, runs the
    pipeline with the prompt variant, and returns compute_reward(rr)."""

    async def evaluate(prompt_text: str) -> float:
        image_path = random.choice(ref_images)
        log.info("Evaluating prompt on image: %s", image_path)
        try:
            rr = await run_flow_with_prompt(image_path=image_path, system_prompt=prompt_text)
            reward = compute_reward(rr)
            log.info("Reward=%.3f for image=%s", reward, os.path.basename(image_path))
            return reward
        except Exception:
            log.exception("Evaluation failed for image %s", image_path)
            return 0.0

    return evaluate


def _start_server(app: FastAPI, port: int) -> None:
    """Run uvicorn in a background thread."""
    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    log.info("Dashboard available at http://127.0.0.1:%d/viz/", port)


async def _main(args: argparse.Namespace) -> None:
    # 1. Collect reference images
    ref_images = _collect_images(args.ref)
    if not ref_images:
        print(f"ERROR: No images found in {args.ref}")
        return
    print(f"Found {len(ref_images)} reference image(s) in {args.ref}")

    # 2. Load root prompt
    root_prompt = ROOT_PROMPT_PATH.read_text(encoding="utf-8").strip()
    print(f"Root prompt loaded ({len(root_prompt)} chars)")

    # 3. Create event store
    os.makedirs("results/mcts", exist_ok=True)
    events_db = args.events_db or DEFAULT_EVENTS_DB
    event_store = EventStore(db_path=events_db)
    print(f"Event store: {events_db}")

    # 4. Build evaluator
    evaluate_fn = _build_evaluator(ref_images)

    # 5. Configure MCTS runner with live tuning params
    params = TuningParams()
    cfg = MCTSConfig(
        budget_usd=args.budget,
        max_variants=args.max_variants,
        num_workers=args.workers,
        cost_per_eval_usd=args.cost_per_eval,
    )
    runner = MCTSRunner(
        config=cfg,
        evaluate_fn=evaluate_fn,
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
    )

    # 7. Wire up visualization dashboard
    viz_configure(runner.tree, runner.pool, event_store, params, tuning_agent)

    # 8. Start FastAPI server in background thread
    app = FastAPI(title="MCTS Prompt Optimizer")
    app.include_router(viz_router)
    _start_server(app, args.port)

    # 9. Start tuning agent in background
    tuning_task = asyncio.create_task(tuning_agent.run_loop())
    print(f"Tuning agent: interval={args.tune_interval}s, auto_apply={args.auto_tune}")

    # 9. Run MCTS — Ctrl+C triggers graceful stop via signal handler
    print(f"Starting MCTS: budget=${cfg.budget_usd}, max_variants={cfg.max_variants}, workers={cfg.num_workers}")
    print(f"Dashboard: http://127.0.0.1:{args.port}/viz/")
    print("Press Ctrl+C to stop early (report will still be written).")

    loop = asyncio.get_running_loop()
    interrupted = False

    def _on_sigint():
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            print("\nCtrl+C received — stopping MCTS gracefully...")
            runner.stop()

    loop.add_signal_handler(signal.SIGINT, _on_sigint)
    loop.add_signal_handler(signal.SIGTERM, _on_sigint)

    await runner.run(root_prompt)

    # Stop tuning agent
    tuning_agent.stop()
    tuning_task.cancel()
    try:
        await tuning_task
    except asyncio.CancelledError:
        pass

    # 10. Write results (works whether run completed or was interrupted)
    result = runner.collect_result()
    status = "interrupted" if interrupted else "completed"
    report = {
        "status": status,
        "best_node_id": result.best_node_id,
        "best_reward": result.best_reward,
        "total_evals": result.total_evals,
        "total_cost_usd": result.total_cost_usd,
        "variant_stats": result.variant_stats,
        "ref_dir": args.ref,
        "ref_images": len(ref_images),
        "budget_usd": cfg.budget_usd,
        "max_variants": cfg.max_variants,
    }

    with open("results/mcts/report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    if result.best_prompt:
        with open("results/mcts/best_prompt.txt", "w", encoding="utf-8") as f:
            f.write(result.best_prompt)

    print(f"\n=== MCTS {'Interrupted' if interrupted else 'Complete'} ===")
    print(f"Best reward:  {result.best_reward:.4f}")
    print(f"Best node:    {result.best_node_id}")
    print(f"Total evals:  {result.total_evals}")
    print(f"Total cost:   ${result.total_cost_usd:.2f}")
    print(f"Report:       results/mcts/report.json")
    print(f"Best prompt:  results/mcts/best_prompt.txt")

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
    ap = argparse.ArgumentParser(description="Run MCTS prompt optimization")
    ap.add_argument("--ref", required=True, help="Path to reference image directory")
    ap.add_argument("--budget", type=float, default=100.0, help="Budget in USD")
    ap.add_argument("--max_variants", type=int, default=15, help="Max tree nodes")
    ap.add_argument("--workers", type=int, default=4, help="Number of parallel workers")
    ap.add_argument("--port", type=int, default=8000, help="Dashboard port")
    ap.add_argument("--cost_per_eval", type=float, default=0.02, help="Cost per evaluation in USD")
    ap.add_argument("--events_db", type=str, default=None, help="Path to events SQLite DB")
    ap.add_argument("--auto_tune", action="store_true", help="Auto-apply tuning agent recommendations")
    ap.add_argument("--tune_interval", type=float, default=60.0, help="Tuning agent interval in seconds")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(_main(args))


if __name__ == "__main__":
    main()
