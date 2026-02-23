# TASKS.md — Role-to-Make-Targets Map

This file tells each role which `make` targets they must keep green before merging.

## Universal for all roles
- `make init` (at least once locally)
- `make test-all` should pass on main branch

## Role 01 — CORE
Must pass:
- `make test-core`
- `make test-pipeline-unit` (listing validation impacts this)

## Role 02 — CACHE
Must pass:
- `make test-cache`
- `make test-orchestrator` (once cache is wired into orchestrator)

## Role 03 — BROWSER WRAPPER
Must pass:
- `pytest -q tests/test_browser_wrapper.py` (add file as needed)
- `make test-scrapers-fixtures`

## Roles 04–06 — SCRAPERS
Must pass:
- `make test-scrapers-fixtures`
Optional local check:
- `make scrape-smoke QUERY="sony wh-1000xm4"`

## Role 07 — AGGREGATOR (or MCTS if repurposed)
If Aggregator:
- `pytest -q tests/test_scraper_aggregator.py`
- `make test-orchestrator`
If MCTS:
- `make test-mcts`
- `make mcts REF=samples/ref_25 MAX_VARIANTS=5 BUDGET=5`

## Roles 08–13 — NORMALIZATION
Must pass:
- `make test-normalize`

## Role 14 — FAST ID + QUERY BUILDER
Must pass:
- `pytest -q tests/test_fast_id.py` (add file)
- `make test-orchestrator`

## Role 15 — PRICING
Must pass:
- `make test-pipeline-unit`
- `make test-orchestrator`

## Role 16 — LISTING GENERATOR
Must pass:
- `make test-pipeline-unit`
- `make test-core`

## Role 17 — ORCHESTRATOR + API
Must pass:
- `make test-orchestrator`
- `make serve-smoke`

## Role 18 — METRICS + REPORT (+ MCTS if bundled)
Must pass:
- `make test-report`
- `make baseline DIR=samples/baseline_10 N=2`
If MCTS bundled:
- `make test-mcts`
