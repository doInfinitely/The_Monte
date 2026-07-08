"""Tests for src.mcts.runner — MCTSRunner."""
import asyncio
from src.mcts.runner import MCTSRunner, MCTSConfig


def test_runner_basic():
    """Runner completes with default evaluate_fn and returns a result."""
    cfg = MCTSConfig(
        budget_usd=1.0,
        max_variants=10,
        num_workers=2,
        cost_per_eval_usd=0.10,
    )
    runner = MCTSRunner(config=cfg)
    result = asyncio.run(runner.run("test prompt"))
    assert result.total_evals > 0
    assert result.total_cost_usd > 0
    assert result.best_prompt != ""


def test_runner_budget_cap():
    """Runner stops when budget is exhausted."""
    cfg = MCTSConfig(
        budget_usd=0.25,
        max_variants=100,
        num_workers=1,
        cost_per_eval_usd=0.10,
    )
    runner = MCTSRunner(config=cfg)
    result = asyncio.run(runner.run("budget test"))
    assert result.total_cost_usd <= 0.35  # may slightly overshoot on last eval


def test_runner_variant_cap():
    """Runner stops when variant cap is reached."""
    cfg = MCTSConfig(
        budget_usd=100.0,
        max_variants=6,
        num_workers=1,
        cost_per_eval_usd=0.01,
    )
    runner = MCTSRunner(config=cfg)
    result = asyncio.run(runner.run("variant test"))
    # Stop condition counts evaluated nodes (N > 0), not total tree size
    evaluated = sum(1 for n in runner.tree.nodes.values() if n.N > 0)
    assert evaluated <= 8  # small margin over max_variants=6


def test_runner_custom_evaluator():
    """Runner uses a custom evaluate_fn."""
    async def always_half(prompt: str) -> float:
        return 0.5

    cfg = MCTSConfig(
        budget_usd=0.50,
        max_variants=8,
        num_workers=1,
        cost_per_eval_usd=0.10,
    )
    runner = MCTSRunner(config=cfg, evaluate_fn=always_half)
    result = asyncio.run(runner.run("custom eval"))
    assert result.total_evals > 0
    # all rewards should be 0.5
    for stat in result.variant_stats:
        if stat["N"] > 0:
            assert abs(stat["Q"] - 0.5) < 1e-6


def test_runner_with_event_store():
    """Runner logs events to an event store."""
    import os, tempfile
    from src.mcts.events import EventStore

    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    store = EventStore(db_path=path)
    try:
        cfg = MCTSConfig(
            budget_usd=0.30,
            max_variants=8,
            num_workers=1,
            cost_per_eval_usd=0.10,
        )
        runner = MCTSRunner(config=cfg, event_store=store)
        asyncio.run(runner.run("event test"))
        assert store.event_count() > 0
    finally:
        store.close()
        os.unlink(path)


def test_runner_result_variant_stats():
    """Runner result includes variant_stats for visited nodes."""
    cfg = MCTSConfig(
        budget_usd=0.50,
        max_variants=8,
        num_workers=1,
        cost_per_eval_usd=0.10,
    )
    runner = MCTSRunner(config=cfg)
    result = asyncio.run(runner.run("stats test"))
    assert len(result.variant_stats) > 0
    assert all("node_id" in s for s in result.variant_stats)
    assert all("N" in s for s in result.variant_stats)
    assert all("Q" in s for s in result.variant_stats)
