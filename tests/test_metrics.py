"""Tests for src/metrics/metrics — RunMetrics model and extract_metrics()."""
from src.metrics.metrics import RunMetrics, extract_metrics
from src.core.models import RunResult, PricingSummary, StageTimings, CostMetrics


def test_run_metrics_defaults():
    """RunMetrics has sensible defaults."""
    m = RunMetrics()
    assert m.run_id == ""
    assert m.completed_e2e is False
    assert m.id_ms == 0
    assert m.estimated_usd == 0.0
    assert m.median_price is None
    assert m.recommended_price is None
    assert m.pricing_confidence == 0.0
    assert m.pricing_confidence_label == "low"
    assert m.error_stage is None
    assert m.error_code is None


def test_extract_from_run_result():
    """extract_metrics correctly maps RunResult fields."""
    rr = RunResult(
        run_id="test-001",
        completed_e2e=True,
        json_valid=True,
        sold_comps_found=15,
        sold_comps_kept=10,
        image_compares=4,
        timings=StageTimings(id_ms=100, price_ms=50, listing_ms=200, total_ms=500),
        cost=CostMetrics(estimated_usd=0.05, tokens_in=1000, tokens_out=500, tool_calls=3),
        pricing=PricingSummary(
            median=75.0, recommended=80.0,
            confidence=0.85, confidence_label="high",
        ),
    )
    m = extract_metrics(rr)

    assert m.run_id == "test-001"
    assert m.completed_e2e is True
    assert m.id_ms == 100
    assert m.price_ms == 50
    assert m.listing_ms == 200
    assert m.total_ms == 500
    assert m.estimated_usd == 0.05
    assert m.tokens_in == 1000
    assert m.sold_comps_found == 15
    assert m.sold_comps_kept == 10
    assert m.image_compares == 4
    assert m.median_price == 75.0
    assert m.recommended_price == 80.0
    assert m.pricing_confidence == 0.85
    assert m.pricing_confidence_label == "high"
    assert m.json_valid is True


def test_extract_missing_pricing():
    """extract_metrics handles None pricing gracefully."""
    rr = RunResult(run_id="no-pricing", pricing=None)
    m = extract_metrics(rr)

    assert m.median_price is None
    assert m.recommended_price is None
    assert m.pricing_confidence == 0.0
    assert m.pricing_confidence_label == "low"


def test_extract_error_fields():
    """extract_metrics captures error stage and code."""
    rr = RunResult(
        run_id="err-run",
        error_stage="comps",
        error_code="scraper_timeout",
    )
    m = extract_metrics(rr)

    assert m.error_stage == "comps"
    assert m.error_code == "scraper_timeout"
    assert m.completed_e2e is False
