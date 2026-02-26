"""Reward signal computation from RunResult for MCTS evaluation."""
from __future__ import annotations

from ..core.models import RunResult
from ..core.schema import validate_run_result


def compute_reward(rr: RunResult) -> float:
    """Compute a weighted composite reward (0-1) from a RunResult.

    Components:
        json_valid      (0.25) — listing passes Etsy schema validation
        pricing_conf    (0.25) — pricing confidence score
        comp_coverage   (0.20) — min(1.0, sold_comps_kept / 10)
        listing_quality (0.20) — heuristic (desc length, tag diversity, materials)
        speed_bonus     (0.10) — max(0, 1 - total_ms / 120_000)
    """
    score = 0.0

    # --- json_valid (0.25) ---
    score += 0.25 * _json_valid_score(rr)

    # --- pricing_confidence (0.25) ---
    score += 0.25 * _pricing_confidence_score(rr)

    # --- comp_coverage (0.20) ---
    score += 0.20 * _comp_coverage_score(rr)

    # --- listing_quality (0.20) ---
    score += 0.20 * _listing_quality_score(rr)

    # --- speed_bonus (0.10) ---
    score += 0.10 * _speed_bonus_score(rr)

    return max(0.0, min(1.0, score))


def _json_valid_score(rr: RunResult) -> float:
    """1.0 if listing passes schema validation, 0.0 otherwise."""
    if rr.listing is None:
        return 0.0
    ok, _ = validate_run_result(rr)
    return 1.0 if ok else 0.0


def _pricing_confidence_score(rr: RunResult) -> float:
    """Return pricing confidence (already 0-1)."""
    if rr.pricing is None:
        return 0.0
    return max(0.0, min(1.0, rr.pricing.confidence))


def _comp_coverage_score(rr: RunResult) -> float:
    """min(1.0, sold_comps_kept / 10)."""
    return min(1.0, rr.sold_comps_kept / 10.0)


def _listing_quality_score(rr: RunResult) -> float:
    """Heuristic listing quality based on description, tags, and materials."""
    if rr.listing is None:
        return 0.0

    listing = rr.listing
    sub_scores = []

    # Description length: 150-400 words is ideal
    word_count = len(listing.description.split())
    if word_count >= 150:
        desc_score = 1.0
    elif word_count >= 50:
        desc_score = word_count / 150.0
    else:
        desc_score = word_count / 150.0
    sub_scores.append(min(1.0, desc_score))

    # Tag diversity: unique lowercase tags / 13
    unique_tags = len(set(t.lower().strip() for t in listing.tags if t.strip()))
    tag_score = min(1.0, unique_tags / 13.0)
    sub_scores.append(tag_score)

    # Non-placeholder materials (not "unknown")
    real_materials = [m for m in listing.materials if m.lower().strip() not in ("unknown", "")]
    mat_score = min(1.0, len(real_materials) / 2.0) if listing.materials else 0.0
    sub_scores.append(mat_score)

    return sum(sub_scores) / len(sub_scores) if sub_scores else 0.0


def _speed_bonus_score(rr: RunResult) -> float:
    """max(0, 1 - total_ms / 120_000)."""
    return max(0.0, 1.0 - rr.timings.total_ms / 120_000.0)
