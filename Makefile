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
	mkdir -p logs results/style_mcts

# --- style MCTS ---
style:
	$(PY) -m scripts.style_run --corpus $(CORPUS) --essay $(ESSAY)

# --- tests ---
test-mcts:
	pytest -q tests/test_mcts_tree.py tests/test_mcts_ucb.py tests/test_mcts_parallel.py tests/test_mcts_events.py tests/test_mcts_runner.py tests/test_mcts_reward.py

test-tuning:
	pytest -q tests/test_tuning_analysis.py

test-viz:
	pytest -q tests/test_viz.py

# --- meta ---
test-all:
	pytest -q
