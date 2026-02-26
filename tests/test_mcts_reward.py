"""Tests for src.mcts.reward — compute_reward()."""
from src.core.models import (
    RunResult, ListingJSON, PricingSummary, StageTimings, CapsConfig,
)
from src.mcts.reward import (
    compute_reward,
    _json_valid_score,
    _pricing_confidence_score,
    _comp_coverage_score,
    _listing_quality_score,
    _speed_bonus_score,
)


def _make_rr(**overrides) -> RunResult:
    """Helper to build a RunResult with sensible defaults."""
    defaults = dict(
        run_id="test-001",
        completed_e2e=True,
        json_valid=True,
        sold_comps_found=12,
        sold_comps_kept=8,
        pricing=PricingSummary(
            median=25.0, iqr=5.0, recommended=27.0,
            confidence=0.8, confidence_label="high",
        ),
        listing=ListingJSON(
            title="Vintage Brass Table Lamp Mid Century Modern",
            description=" ".join(["word"] * 160),  # 160 words
            tags=[
                "vintage lamp", "brass lamp", "table lamp", "mid century",
                "modern decor", "desk lamp", "antique lamp", "retro",
                "home decor", "lighting", "gold lamp", "accent lamp", "MCM",
            ],
            materials=["brass", "fabric shade"],
            flaws=["Minor patina on base"],
            category_hints=["Home & Living", "Lighting"],
        ),
        timings=StageTimings(id_ms=2000, price_ms=5000, listing_ms=8000, total_ms=15000),
    )
    defaults.update(overrides)
    return RunResult(**defaults)


# --- json_valid ---

def test_json_valid_score_valid():
    rr = _make_rr()
    assert _json_valid_score(rr) == 1.0


def test_json_valid_score_no_listing():
    rr = _make_rr(listing=None, completed_e2e=False)
    assert _json_valid_score(rr) == 0.0


def test_json_valid_score_bad_tags():
    """Listing with wrong tag count fails validation."""
    bad_listing = ListingJSON(
        title="Test",
        description="desc",
        tags=["a", "b"],  # only 2 tags, needs 13
        materials=["wood"],
        flaws=[],
        category_hints=[],
    )
    rr = _make_rr(listing=bad_listing)
    assert _json_valid_score(rr) == 0.0


# --- pricing_confidence ---

def test_pricing_confidence_high():
    rr = _make_rr(pricing=PricingSummary(confidence=0.9, confidence_label="high"))
    assert abs(_pricing_confidence_score(rr) - 0.9) < 1e-6


def test_pricing_confidence_zero():
    rr = _make_rr(pricing=PricingSummary(confidence=0.0, confidence_label="low"))
    assert _pricing_confidence_score(rr) == 0.0


def test_pricing_confidence_none():
    rr = _make_rr(pricing=None)
    assert _pricing_confidence_score(rr) == 0.0


# --- comp_coverage ---

def test_comp_coverage_full():
    rr = _make_rr(sold_comps_kept=10)
    assert _comp_coverage_score(rr) == 1.0


def test_comp_coverage_over():
    rr = _make_rr(sold_comps_kept=20)
    assert _comp_coverage_score(rr) == 1.0  # capped at 1.0


def test_comp_coverage_partial():
    rr = _make_rr(sold_comps_kept=5)
    assert abs(_comp_coverage_score(rr) - 0.5) < 1e-6


def test_comp_coverage_zero():
    rr = _make_rr(sold_comps_kept=0)
    assert _comp_coverage_score(rr) == 0.0


# --- listing_quality ---

def test_listing_quality_good():
    rr = _make_rr()
    score = _listing_quality_score(rr)
    assert score > 0.5  # good listing should score well


def test_listing_quality_no_listing():
    rr = _make_rr(listing=None, completed_e2e=False)
    assert _listing_quality_score(rr) == 0.0


def test_listing_quality_short_desc():
    """Short description should reduce quality score."""
    short_listing = ListingJSON(
        title="Test Item",
        description="Short.",
        tags=[f"tag{i}" for i in range(13)],
        materials=["ceramic"],
        flaws=[],
        category_hints=[],
    )
    rr = _make_rr(listing=short_listing)
    score = _listing_quality_score(rr)
    assert score < 0.8  # penalized for short description


def test_listing_quality_unknown_materials():
    """Placeholder materials should reduce quality."""
    listing = ListingJSON(
        title="Test",
        description=" ".join(["word"] * 160),
        tags=[f"tag{i}" for i in range(13)],
        materials=["unknown"],
        flaws=[],
        category_hints=[],
    )
    rr = _make_rr(listing=listing)
    score = _listing_quality_score(rr)
    # should be lower than a listing with real materials
    rr2 = _make_rr()
    score2 = _listing_quality_score(rr2)
    assert score < score2


# --- speed_bonus ---

def test_speed_bonus_fast():
    rr = _make_rr(timings=StageTimings(total_ms=0))
    assert _speed_bonus_score(rr) == 1.0


def test_speed_bonus_slow():
    rr = _make_rr(timings=StageTimings(total_ms=120_000))
    assert _speed_bonus_score(rr) == 0.0


def test_speed_bonus_very_slow():
    rr = _make_rr(timings=StageTimings(total_ms=200_000))
    assert _speed_bonus_score(rr) == 0.0  # clamped at 0


def test_speed_bonus_mid():
    rr = _make_rr(timings=StageTimings(total_ms=60_000))
    assert abs(_speed_bonus_score(rr) - 0.5) < 1e-6


# --- composite compute_reward ---

def test_compute_reward_full_quality():
    """A good RunResult should score well overall."""
    rr = _make_rr()
    reward = compute_reward(rr)
    assert 0.5 < reward <= 1.0


def test_compute_reward_no_listing():
    """Missing listing tanks the reward."""
    rr = _make_rr(listing=None, completed_e2e=False)
    reward = compute_reward(rr)
    assert reward < 0.5


def test_compute_reward_bounds():
    """Reward is always in [0, 1]."""
    rr = _make_rr()
    reward = compute_reward(rr)
    assert 0.0 <= reward <= 1.0


def test_compute_reward_zero_everything():
    rr = RunResult(run_id="empty")
    reward = compute_reward(rr)
    assert 0.0 <= reward <= 1.0
