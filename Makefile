PY=python
PIP=pip

# --- tooling ---
lint:
	$(PY) -m ruff check src tests || true
	$(PY) -m black --check src tests || true

format:
	$(PY) -m black src tests
	$(PY) -m ruff check --fix src tests

# --- install / init ---
init:
	$(PIP) install -U pip
	$(PIP) install -r requirements.txt
	$(PY) -m playwright install || true
	mkdir -p logs results results/mcts src/scrapers/fixtures samples/baseline_10 samples/ref_25

# --- core contracts ---
test-core:
	pytest -q tests/test_core_models.py tests/test_core_schema.py tests/test_etsy_rules.py

# --- cache ---
test-cache:
	pytest -q tests/test_cache.py

# --- scrapers (offline fixtures + aggregator) ---
test-scrapers-fixtures:
	pytest -q tests/test_scraper_ebay.py tests/test_scraper_mercari.py tests/test_scraper_poshmark.py tests/test_scraper_aggregator.py

# optional live smoke (not in CI)
scrape-smoke:
	$(PY) -m scripts.scrape_smoke --query "$(QUERY)"

# --- normalize ---
test-normalize:
	pytest -q tests/test_price_parse.py tests/test_condition.py tests/test_bundle.py tests/test_dedupe.py tests/test_score.py tests/test_filter_rank.py

# --- pipeline unit tests (pricing + listing + fast_id + query_builder + stream) ---
test-pipeline-unit:
	pytest -q tests/test_pricing.py tests/test_listing.py tests/test_fast_id.py tests/test_query_builder.py tests/test_stream.py

# --- orchestrator / api ---
test-orchestrator:
	pytest -q tests/test_orchestrator.py tests/test_api.py

serve:
	$(PY) -m src.api.app

serve-smoke:
	$(PY) -m scripts.serve_smoke

# --- metrics / baseline ---
baseline:
	$(PY) -m scripts.baseline_10 --dir "$(DIR)" --n $(N)

report:
	$(PY) -m scripts.report --log "$(LOG)"

test-report:
	pytest -q tests/test_report.py

# --- metrics ---
test-metrics:
	pytest -q tests/test_metrics.py tests/test_metrics_report.py

# --- MCTS ---
mcts:
	$(PY) -m scripts.mcts_run --ref "$(REF)" --max_variants $(MAX_VARIANTS) --budget $(BUDGET)

test-mcts:
	pytest -q tests/test_mcts_tree.py tests/test_mcts_ucb.py tests/test_mcts_parallel.py tests/test_mcts_events.py tests/test_mcts_runner.py tests/test_mcts_reward.py

test-tuning:
	pytest -q tests/test_tuning_analysis.py

test-viz:
	pytest -q tests/test_viz.py

test-browser:
	pytest -q tests/test_browser_wrapper.py

viz:
	$(PY) -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --reload

# --- meta ---
test-all:
	pytest -q
