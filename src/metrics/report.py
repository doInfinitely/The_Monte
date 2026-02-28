"""Reusable report generator for aggregating pipeline run metrics."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Union

from .metrics import RunMetrics


def p95(xs: List[float]) -> Optional[float]:
    """Return the 95th-percentile value, or None for empty lists."""
    if not xs:
        return None
    xs = sorted(xs)
    idx = max(0, math.ceil(0.95 * len(xs)) - 1)
    return xs[idx]


def _metrics_from_dict(d: Dict[str, Any]) -> RunMetrics:
    """Convert a raw JSONL dict (e.g. from scripts/baseline) into RunMetrics.

    Supports both nested format (timings.id_ms, cost.estimated_usd) and
    flat format (id_ms, estimated_usd) as produced by extract_metrics().
    """
    timings = d.get("timings", {})
    cost = d.get("cost", {})
    pricing = d.get("pricing", {}) or {}

    return RunMetrics(
        run_id=d.get("run_id", ""),
        completed_e2e=bool(d.get("completed_e2e", False)),
        id_ms=d.get("id_ms", timings.get("id_ms", 0)),
        price_ms=d.get("price_ms", timings.get("price_ms", 0)),
        listing_ms=d.get("listing_ms", timings.get("listing_ms", 0)),
        total_ms=d.get("total_ms", timings.get("total_ms", 0)),
        estimated_usd=d.get("estimated_usd", cost.get("estimated_usd", 0.0)),
        tokens_in=d.get("tokens_in", cost.get("tokens_in", 0)),
        tokens_out=d.get("tokens_out", cost.get("tokens_out", 0)),
        tool_calls=d.get("tool_calls", cost.get("tool_calls", 0)),
        sold_comps_found=d.get("sold_comps_found", 0),
        sold_comps_kept=d.get("sold_comps_kept", 0),
        image_compares=d.get("image_compares", 0),
        median_price=d.get("median_price", pricing.get("median")),
        recommended_price=d.get("recommended_price", pricing.get("recommended")),
        pricing_confidence=d.get("pricing_confidence", pricing.get("confidence", 0.0)),
        pricing_confidence_label=d.get("pricing_confidence_label", pricing.get("confidence_label", "low")),
        json_valid=bool(d.get("json_valid", False)),
        error_stage=d.get("error_stage"),
        error_code=d.get("error_code"),
    )


def _to_metrics(item: Union[RunMetrics, Dict[str, Any]]) -> RunMetrics:
    """Normalize input to RunMetrics."""
    if isinstance(item, RunMetrics):
        return item
    return _metrics_from_dict(item)


def generate_report(runs: List[Union[RunMetrics, Dict[str, Any]]]) -> Dict[str, Any]:
    """Aggregate a list of run results/metrics into a summary report.

    Accepts RunMetrics objects or raw dicts (JSONL backward compat).
    Output format matches the existing ``scripts/report.py`` output.
    """
    if not runs:
        return {
            "n_runs": 0,
            "completion_rate": 0.0,
            "json_validity_rate": 0.0,
            "sold_comps_kept_avg": 0.0,
            "sold_comps_kept_p95": None,
            "avg_image_compares": 0.0,
            "latency_ms": {
                "id_avg": 0.0, "id_p95": None,
                "price_avg": 0.0, "price_p95": None,
                "listing_avg": 0.0, "listing_p95": None,
            },
            "cost_usd": {"avg": 0.0, "p95": None},
        }

    metrics = [_to_metrics(r) for r in runs]
    n = len(metrics)

    completed = [m for m in metrics if m.completed_e2e]
    completion_rate = len(completed) / n

    sold_kept = [m.sold_comps_kept for m in metrics]
    img_compares = [m.image_compares for m in metrics]
    json_valid = [1 if m.json_valid else 0 for m in metrics]

    id_ms = [m.id_ms for m in metrics]
    price_ms = [m.price_ms for m in metrics]
    listing_ms = [m.listing_ms for m in metrics]
    costs = [m.estimated_usd for m in metrics]

    return {
        "n_runs": n,
        "completion_rate": completion_rate,
        "json_validity_rate": sum(json_valid) / n,
        "sold_comps_kept_avg": sum(sold_kept) / n,
        "sold_comps_kept_p95": p95(sold_kept),
        "avg_image_compares": sum(img_compares) / n,
        "latency_ms": {
            "id_avg": sum(id_ms) / n,
            "id_p95": p95(id_ms),
            "price_avg": sum(price_ms) / n,
            "price_p95": p95(price_ms),
            "listing_avg": sum(listing_ms) / n,
            "listing_p95": p95(listing_ms),
        },
        "cost_usd": {
            "avg": sum(costs) / n,
            "p95": p95(costs),
        },
    }
