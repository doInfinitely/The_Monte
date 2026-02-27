"""Structured RunMetrics model and extraction helpers."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from ..core.models import RunResult


class RunMetrics(BaseModel):
    """Flat extraction of key metrics from a RunResult."""

    run_id: str = ""
    completed_e2e: bool = False

    # Latencies (ms)
    id_ms: int = 0
    price_ms: int = 0
    listing_ms: int = 0
    total_ms: int = 0

    # Costs
    estimated_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    tool_calls: int = 0

    # Comp counts
    sold_comps_found: int = 0
    sold_comps_kept: int = 0
    image_compares: int = 0

    # Pricing
    median_price: Optional[float] = None
    recommended_price: Optional[float] = None
    pricing_confidence: float = 0.0
    pricing_confidence_label: str = "low"

    # Validity / errors
    json_valid: bool = False
    error_stage: Optional[str] = None
    error_code: Optional[str] = None


def extract_metrics(rr: RunResult) -> RunMetrics:
    """Extract a flat RunMetrics from a RunResult."""
    pricing = rr.pricing
    return RunMetrics(
        run_id=rr.run_id,
        completed_e2e=rr.completed_e2e,
        id_ms=rr.timings.id_ms,
        price_ms=rr.timings.price_ms,
        listing_ms=rr.timings.listing_ms,
        total_ms=rr.timings.total_ms,
        estimated_usd=rr.cost.estimated_usd,
        tokens_in=rr.cost.tokens_in,
        tokens_out=rr.cost.tokens_out,
        tool_calls=rr.cost.tool_calls,
        sold_comps_found=rr.sold_comps_found,
        sold_comps_kept=rr.sold_comps_kept,
        image_compares=rr.image_compares,
        median_price=pricing.median if pricing else None,
        recommended_price=pricing.recommended if pricing else None,
        pricing_confidence=pricing.confidence if pricing else 0.0,
        pricing_confidence_label=pricing.confidence_label if pricing else "low",
        json_valid=rr.json_valid,
        error_stage=rr.error_stage,
        error_code=rr.error_code,
    )
