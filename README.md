# The Monte — MCTS Writing Style Optimizer

Monte Carlo Tree Search over essay variants to match a target author's
writing style, measured by [StyleDistance](https://arxiv.org/abs/2410.12757)
content-independent style embeddings.

## How it works

1. **Build a style profile** from the author's corpus (Reddit history, markdown files, etc.)
2. **Seed the tree** with your draft essay
3. **MCTS loop**: expand (LLM rewrites with varied style), evaluate (cosine similarity to author centroid), backpropagate, select
4. **Output**: ranked variants sorted by style similarity score

## Quick start

```bash
make init
python -m scripts.style_run \
    --corpus reddit_history.json \
    --essay draft.md \
    --budget 5.0 \
    --max_variants 20
```

## CLI options

| Flag | Default | Description |
|------|---------|-------------|
| `--corpus` | (required) | Author corpus: Reddit JSON, directory of `.md`/`.txt`, or single file |
| `--essay` | (required) | Essay to style-optimize |
| `--budget` | 5.0 | Budget in USD |
| `--max_variants` | 20 | Max variants to explore |
| `--workers` | 2 | Parallel MCTS workers |
| `--max_depth` | 6 | Max tree depth |
| `--port` | 8000 | Viz dashboard port |
| `--auto_tune` | off | Auto-apply tuning agent recommendations |
| `--tune_interval` | 60 | Tuning agent interval (seconds) |
| `--rewrite_provider` | anthropic | LLM for style rewrites (`anthropic` or `openai`) |
| `--tuning_provider` | anthropic | LLM for tuning agent |

## Dashboard

A live visualization dashboard runs at `http://127.0.0.1:8000/viz/` during
MCTS runs, showing the search tree, UCB scores, and worker activity.

## Testing

```bash
make test-all
```

## Project structure

```
src/
  core/       — config and settings
  mcts/       — tree, UCB, runner, reward (StyleDistance), events
  viz/        — FastAPI dashboard + WebSocket live updates
  tuning/     — autonomous UCB parameter tuning agent
scripts/
  style_run.py — main entry point
tests/        — pytest suite
```
