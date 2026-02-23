# CI / Verification Checklist

## PR-level required checks (fast, offline)
Run these locally before opening a PR:

1) `make lint` (if enabled)
2) `make test-core`
3) `make test-cache`
4) `make test-normalize`
5) `make test-scrapers-fixtures`
6) `make test-pipeline-unit`

If your PR touches orchestrator/API:
7) `make test-orchestrator`

If your PR touches reporting:
8) `make test-report`

If your PR touches MCTS:
9) `make test-mcts`

---

## Integration / demo readiness (run before demo)
1) `make test-all`
2) `make serve-smoke`
3) `make baseline DIR=samples/baseline_10 N=10`
4) `make report LOG=logs/baseline.jsonl`

Expected:
- baseline run outputs in `results/run_*.json`
- KPI summary printed:
  - completion rate
  - JSON validity rate
  - avg + p95 latency (ID/price/listing)
  - avg comps pulled + sold comps kept
  - avg image comparisons
  - avg + p95 cost per run (can be placeholder until integrated with your OpenAI cost estimator)

---

## MCTS experiment run (bounded)
Run:
- `make mcts REF=samples/ref_25 MAX_VARIANTS=15 BUDGET=100`

Expected:
- `results/mcts/best_prompt.txt`
- `results/mcts/report.json` with:
  - locked prompt id
  - completion rate
  - sold comps kept stats
  - JSON validity
  - latency stats
  - avg + p95 cost per run
  - avg comps pulled
  - avg image comparisons

---

## Hard invariants (must always hold)
- Caps enforced at runtime:
  - `max_text_comps_fetched`
  - `max_comps_kept`
  - `max_image_compares`
- Cache enabled by default with TTL=24h
- Orchestrator streams events in this order:
  1) `id_candidates`
  2) `comps_partial`
  3) `price_ready`
  4) `listing_ready`
  5) `run_complete`
- Listing JSON always passes Etsy constraints (validator/fixer)
- Best-effort completion (don’t crash the whole run if one source fails)
