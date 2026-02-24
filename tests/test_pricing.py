from datetime import datetime, timezone

import pytest

from src.pipeline.pricing import (
    _extract_prices,
    _quartiles,
    _count_confidence,
    _spread_confidence,
    _proof_confidence,
    _confidence_label,
    _sanity_clamp,
    _ABSOLUTE_FLOOR_USD,
    _ABSOLUTE_CEILING_USD,
    _FENCE_K,
    compute_pricing,
)
from src.core.models import CompsRecord, PricingSummary


NOW = datetime.now(timezone.utc).isoformat()


def _comp(
    price: float,
    *,
    usd: float | None = None,
    proof: float = 0.0,
    source: str = "ebay",
) -> CompsRecord:
    return CompsRecord(
        source=source,
        listing_id=str(price),
        url="https://example.com",
        status="sold",
        scraped_at=NOW,
        total_price=price,
        total_price_usd=usd if usd is not None else price,
        proof_confidence=proof,
    )


# ── _extract_prices ─────────────────────────────────────────────

class TestExtractPrices:
    def test_prefers_usd(self):
        c = _comp(10.0, usd=12.0)
        assert _extract_prices([c]) == [12.0]

    def test_falls_back_to_total(self):
        c = CompsRecord(
            source="ebay", listing_id="1", url="u", scraped_at=NOW,
            total_price=7.5, total_price_usd=None,
        )
        assert _extract_prices([c]) == [7.5]

    def test_skips_zero_and_negative(self):
        comps = [_comp(0.0), _comp(-3.0), _comp(5.0)]
        assert _extract_prices(comps) == [5.0]

    def test_skips_none(self):
        c = CompsRecord(
            source="ebay", listing_id="1", url="u", scraped_at=NOW,
            total_price=None, total_price_usd=None,
        )
        assert _extract_prices([c]) == []


# ── _quartiles ───────────────────────────────────────────────────

class TestQuartiles:
    def test_basic(self):
        q1, q2, q3 = _quartiles([10.0, 20.0, 30.0, 40.0, 50.0])
        assert q1 == pytest.approx(15.0, abs=5)
        assert q2 == pytest.approx(30.0, abs=1)
        assert q3 == pytest.approx(45.0, abs=5)
        assert q3 >= q1

    def test_returns_three_values(self):
        result = _quartiles([1.0, 2.0, 3.0])
        assert len(result) == 3


# ── _count_confidence ────────────────────────────────────────────

class TestCountConfidence:
    def test_zero(self):
        assert _count_confidence(0) == 0.0

    def test_one_or_two(self):
        assert _count_confidence(1) == 0.15
        assert _count_confidence(2) == 0.15

    def test_three_to_four(self):
        assert _count_confidence(3) == 0.35
        assert _count_confidence(4) == 0.35

    def test_five_to_nine(self):
        assert _count_confidence(5) == 0.60
        assert _count_confidence(9) == 0.60

    def test_ten_to_fourteen(self):
        assert _count_confidence(10) == 0.80
        assert _count_confidence(14) == 0.80

    def test_fifteen_plus(self):
        assert _count_confidence(15) == 1.0
        assert _count_confidence(100) == 1.0

    def test_monotonic(self):
        prev = -1
        for n in [0, 1, 3, 5, 10, 15]:
            c = _count_confidence(n)
            assert c >= prev
            prev = c


# ── _spread_confidence ───────────────────────────────────────────

class TestSpreadConfidence:
    def test_zero_median_returns_zero(self):
        assert _spread_confidence(5.0, 0.0) == 0.0

    def test_very_tight(self):
        assert _spread_confidence(1.0, 100.0) == 1.0

    def test_moderate(self):
        c = _spread_confidence(20.0, 100.0)
        assert 0.5 < c < 1.0

    def test_wide(self):
        c = _spread_confidence(90.0, 100.0)
        assert c <= 0.40

    def test_monotonically_decreasing(self):
        meds = [100.0] * 5
        iqrs = [5, 15, 35, 60, 90]
        confs = [_spread_confidence(iqr, med) for iqr, med in zip(iqrs, meds)]
        for i in range(len(confs) - 1):
            assert confs[i] >= confs[i + 1]


# ── _proof_confidence ────────────────────────────────────────────

class TestProofConfidence:
    def test_no_comps(self):
        assert _proof_confidence([]) == 0.0

    def test_zero_proof(self):
        assert _proof_confidence([_comp(10.0, proof=0.0)]) == 0.0

    def test_mixed_proof(self):
        comps = [_comp(10.0, proof=0.8), _comp(10.0, proof=0.4)]
        assert _proof_confidence(comps) == pytest.approx(0.6, abs=0.01)


# ── _confidence_label ────────────────────────────────────────────

class TestConfidenceLabel:
    def test_high(self):
        assert _confidence_label(0.70) == "high"
        assert _confidence_label(0.99) == "high"

    def test_medium(self):
        assert _confidence_label(0.40) == "medium"
        assert _confidence_label(0.69) == "medium"

    def test_low(self):
        assert _confidence_label(0.0) == "low"
        assert _confidence_label(0.39) == "low"


# ── _sanity_clamp ────────────────────────────────────────────────

class TestSanityClamp:
    def test_within_fences(self):
        price, clamped = _sanity_clamp(50.0, 40.0, 60.0, 20.0)
        assert price == 50.0
        assert clamped is False

    def test_clamps_below_lower_fence(self):
        price, clamped = _sanity_clamp(0.10, 10.0, 20.0, 10.0)
        assert clamped is True
        assert price >= _ABSOLUTE_FLOOR_USD

    def test_clamps_above_upper_fence(self):
        price, clamped = _sanity_clamp(999_999.0, 10.0, 20.0, 10.0)
        assert clamped is True
        assert price <= _ABSOLUTE_CEILING_USD

    def test_absolute_floor(self):
        price, _ = _sanity_clamp(0.01, 0.01, 0.02, 0.01)
        assert price >= _ABSOLUTE_FLOOR_USD

    def test_tukey_fence_logic(self):
        q1, q3, iqr = 20.0, 40.0, 20.0
        upper_fence = q3 + _FENCE_K * iqr
        price, clamped = _sanity_clamp(upper_fence + 100, q1, q3, iqr)
        assert clamped is True
        assert price <= upper_fence


# ── compute_pricing (integration) ────────────────────────────────

class TestComputePricing:
    def test_empty_comps(self):
        ps = compute_pricing([])
        assert ps.median is None
        assert ps.recommended is None
        assert ps.low_evidence is True
        assert ps.confidence == 0.0

    def test_single_comp(self):
        ps = compute_pricing([_comp(20.0)])
        assert ps.median == 20.0
        assert ps.recommended == 20.0
        assert ps.low_evidence is True
        assert ps.iqr is None

    def test_two_comps_low_evidence(self):
        ps = compute_pricing([_comp(10.0), _comp(12.0)])
        assert ps.low_evidence is True
        assert ps.median == 11.0
        assert ps.iqr is None

    def test_three_comps_computes_iqr(self):
        ps = compute_pricing([_comp(10.0), _comp(15.0), _comp(20.0)])
        assert ps.iqr is not None
        assert ps.iqr >= 0

    def test_five_comps_not_low_evidence(self):
        comps = [_comp(float(p)) for p in [10, 12, 15, 18, 20]]
        ps = compute_pricing(comps)
        assert ps.low_evidence is False

    def test_many_comps_tight_spread(self):
        comps = [_comp(p, proof=0.8) for p in [49, 50, 50, 51, 52, 50, 49, 51]]
        ps = compute_pricing(comps)
        assert ps.low_evidence is False
        assert ps.confidence_label in ("medium", "high")
        assert 49 <= ps.recommended <= 52

    def test_wide_spread(self):
        comps = [_comp(p) for p in [5, 10, 50, 100, 500]]
        ps = compute_pricing(comps)
        assert ps.iqr > 0
        assert ps.median == 50.0

    def test_sanity_clamp_triggers_low_price(self):
        comps = [_comp(0.05), _comp(0.10), _comp(0.15)]
        ps = compute_pricing(comps)
        assert ps.sanity_clamped is True
        assert ps.recommended >= _ABSOLUTE_FLOOR_USD

    def test_sanity_clamp_triggers_high_price(self):
        comps = [_comp(60_000), _comp(70_000), _comp(80_000)]
        ps = compute_pricing(comps)
        assert ps.sanity_clamped is True
        assert ps.recommended <= _ABSOLUTE_CEILING_USD

    def test_no_sanity_clamp_normal(self):
        comps = [_comp(25.0), _comp(30.0), _comp(35.0)]
        ps = compute_pricing(comps)
        assert ps.sanity_clamped is False

    def test_usd_preferred_over_total(self):
        comps = [
            _comp(100.0, usd=10.0),
            _comp(200.0, usd=20.0),
            _comp(300.0, usd=30.0),
        ]
        ps = compute_pricing(comps)
        assert ps.median == 20.0

    def test_confidence_increases_with_volume(self):
        few = compute_pricing([_comp(10.0, proof=0.5) for _ in range(3)])
        many = compute_pricing([_comp(10.0, proof=0.5) for _ in range(15)])
        assert many.confidence > few.confidence

    def test_confidence_increases_with_proof(self):
        low_proof = compute_pricing([_comp(10.0, proof=0.1) for _ in range(5)])
        high_proof = compute_pricing([_comp(10.0, proof=0.9) for _ in range(5)])
        assert high_proof.confidence > low_proof.confidence

    def test_marks_included_in_stats(self):
        comps = [_comp(10.0), _comp(20.0), _comp(30.0)]
        compute_pricing(comps)
        assert all(c.included_in_stats for c in comps)

    def test_returns_pricingsummary_type(self):
        ps = compute_pricing([_comp(10.0)])
        assert isinstance(ps, PricingSummary)

    def test_currency_defaults_usd(self):
        ps = compute_pricing([_comp(10.0)])
        assert ps.currency == "USD"
