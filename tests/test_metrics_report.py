"""Tests for src/metrics/report — report generator module."""
from src.metrics.report import p95, generate_report
from src.metrics.metrics import RunMetrics


# -- p95 -----------------------------------------------------------------------

def test_p95_normal():
    assert p95([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]) == 10


def test_p95_empty():
    assert p95([]) is None


def test_p95_single():
    assert p95([42]) == 42


def test_p95_two():
    assert p95([1, 100]) == 100


# -- generate_report -----------------------------------------------------------

def test_empty_runs():
    report = generate_report([])
    assert report["n_runs"] == 0
    assert report["completion_rate"] == 0.0
    assert report["sold_comps_kept_p95"] is None


def test_single_run_metrics():
    m = RunMetrics(
        run_id="r1",
        completed_e2e=True,
        json_valid=True,
        id_ms=100,
        price_ms=50,
        listing_ms=200,
        total_ms=500,
        estimated_usd=0.03,
        sold_comps_kept=8,
        image_compares=2,
    )
    report = generate_report([m])

    assert report["n_runs"] == 1
    assert report["completion_rate"] == 1.0
    assert report["json_validity_rate"] == 1.0
    assert report["sold_comps_kept_avg"] == 8
    assert report["latency_ms"]["id_avg"] == 100
    assert report["cost_usd"]["avg"] == 0.03


def test_mixed_runs():
    runs = [
        RunMetrics(run_id="r1", completed_e2e=True, json_valid=True,
                   id_ms=100, sold_comps_kept=10, estimated_usd=0.02),
        RunMetrics(run_id="r2", completed_e2e=False, json_valid=False,
                   id_ms=200, sold_comps_kept=0, estimated_usd=0.05),
    ]
    report = generate_report(runs)

    assert report["n_runs"] == 2
    assert report["completion_rate"] == 0.5
    assert report["json_validity_rate"] == 0.5
    assert report["sold_comps_kept_avg"] == 5.0


def test_raw_dicts():
    """generate_report accepts raw dicts (JSONL backward compat)."""
    raw = {
        "run_id": "raw1",
        "completed_e2e": True,
        "json_valid": True,
        "sold_comps_kept": 12,
        "image_compares": 3,
        "timings": {"id_ms": 150, "price_ms": 40, "listing_ms": 300, "total_ms": 600},
        "cost": {"estimated_usd": 0.04},
        "pricing": {"median": 50.0, "recommended": 55.0, "confidence": 0.7, "confidence_label": "medium"},
    }
    report = generate_report([raw])

    assert report["n_runs"] == 1
    assert report["completion_rate"] == 1.0
    assert report["sold_comps_kept_avg"] == 12
    assert report["latency_ms"]["id_avg"] == 150


def test_run_metrics_input():
    """Explicit RunMetrics objects work correctly."""
    m = RunMetrics(run_id="m1", completed_e2e=True, json_valid=True,
                   sold_comps_kept=5, estimated_usd=0.01)
    report = generate_report([m])
    assert report["sold_comps_kept_avg"] == 5
    assert report["cost_usd"]["avg"] == 0.01
