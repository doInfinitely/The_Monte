"""Tests for src.core.models — Pydantic models, enums, validators, and constraints."""

import pytest
from pydantic import ValidationError

from src.core.models import (
    CapsConfig,
    CompsRecord,
    ConditionGrade,
    ConfidenceLabel,
    CostMetrics,
    ErrorCode,
    ETSY_TAG_COUNT,
    ETSY_TAG_MAX_LEN,
    ETSY_TITLE_MAX,
    ListingJSON,
    ListingStatus,
    PricingSummary,
    RunResult,
    Source,
    StageName,
    StageTimings,
)


# ---------------------------------------------------------------------------
# Type alias / Literal sanity
# ---------------------------------------------------------------------------

class TestLiteralAliases:
    def test_source_values(self):
        for s in ("ebay", "mercari", "poshmark"):
            rec = CompsRecord(
                source=s, listing_id="1", url="http://x", scraped_at="2025-01-01T00:00:00Z"
            )
            assert rec.source == s

    def test_source_rejects_unknown(self):
        with pytest.raises(ValidationError):
            CompsRecord(
                source="amazon", listing_id="1", url="http://x", scraped_at="2025-01-01T00:00:00Z"
            )

    def test_listing_status_values(self):
        for status in ("sold", "active", "unknown"):
            rec = CompsRecord(
                source="ebay", listing_id="1", url="http://x",
                scraped_at="2025-01-01T00:00:00Z", status=status,
            )
            assert rec.status == status

    def test_condition_grade_values(self):
        for grade in ("new", "like_new", "good", "fair", "parts", "unknown"):
            rec = CompsRecord(
                source="ebay", listing_id="1", url="http://x",
                scraped_at="2025-01-01T00:00:00Z", condition_grade=grade,
            )
            assert rec.condition_grade == grade

    def test_confidence_label_values(self):
        for label in ("low", "medium", "high"):
            ps = PricingSummary(confidence_label=label)
            assert ps.confidence_label == label


# ---------------------------------------------------------------------------
# StageName enum
# ---------------------------------------------------------------------------

class TestStageName:
    def test_members(self):
        expected = {"id", "comps", "normalize", "pricing", "listing", "stream"}
        assert {s.value for s in StageName} == expected

    def test_str_behaviour(self):
        assert StageName.PRICING == "pricing"
        assert str(StageName.COMPS) == "StageName.COMPS"

    def test_from_value(self):
        assert StageName("id") is StageName.ID


# ---------------------------------------------------------------------------
# ErrorCode enum
# ---------------------------------------------------------------------------

class TestErrorCode:
    def test_members_exist(self):
        expected = {
            "none", "scraper_timeout", "scraper_blocked", "scraper_parse_error",
            "no_comps_found", "low_evidence", "listing_validation",
            "listing_fix_failed", "id_failed", "budget_exceeded", "internal",
        }
        assert {e.value for e in ErrorCode} == expected

    def test_str_comparison(self):
        assert ErrorCode.INTERNAL == "internal"


# ---------------------------------------------------------------------------
# CapsConfig
# ---------------------------------------------------------------------------

class TestCapsConfig:
    def test_defaults(self):
        c = CapsConfig()
        assert c.max_text_comps_fetched == 40
        assert c.max_comps_kept == 20
        assert c.max_image_compares == 8

    def test_custom_values(self):
        c = CapsConfig(max_text_comps_fetched=100, max_comps_kept=50, max_image_compares=10)
        assert c.max_text_comps_fetched == 100

    def test_negative_fetched_rejected(self):
        with pytest.raises(ValidationError, match="non-negative"):
            CapsConfig(max_text_comps_fetched=-1)

    def test_negative_kept_rejected(self):
        with pytest.raises(ValidationError, match="non-negative"):
            CapsConfig(max_comps_kept=-5)

    def test_negative_image_compares_rejected(self):
        with pytest.raises(ValidationError, match="non-negative"):
            CapsConfig(max_image_compares=-1)

    def test_kept_exceeds_fetched_rejected(self):
        with pytest.raises(ValidationError, match="cannot exceed"):
            CapsConfig(max_text_comps_fetched=10, max_comps_kept=20)

    def test_kept_equals_fetched_ok(self):
        c = CapsConfig(max_text_comps_fetched=20, max_comps_kept=20)
        assert c.max_comps_kept == 20

    def test_zero_caps_ok(self):
        c = CapsConfig(max_text_comps_fetched=0, max_comps_kept=0, max_image_compares=0)
        assert c.max_comps_kept == 0


# ---------------------------------------------------------------------------
# StageTimings
# ---------------------------------------------------------------------------

class TestStageTimings:
    def test_defaults_all_zero(self):
        t = StageTimings()
        assert t.id_ms == 0
        assert t.price_ms == 0
        assert t.listing_ms == 0
        assert t.total_ms == 0

    def test_negative_timing_rejected(self):
        with pytest.raises(ValidationError, match="non-negative"):
            StageTimings(id_ms=-1)

    def test_positive_values(self):
        t = StageTimings(id_ms=100, price_ms=200, listing_ms=300, total_ms=600)
        assert t.total_ms == 600


# ---------------------------------------------------------------------------
# CostMetrics
# ---------------------------------------------------------------------------

class TestCostMetrics:
    def test_defaults(self):
        cm = CostMetrics()
        assert cm.estimated_usd == 0.0
        assert cm.tool_calls == 0
        assert cm.cache_hits == {}

    def test_negative_usd_rejected(self):
        with pytest.raises(ValidationError, match="non-negative"):
            CostMetrics(estimated_usd=-0.01)

    def test_cache_tracking(self):
        cm = CostMetrics(cache_hits={"id": 3}, cache_misses={"id": 1})
        assert cm.cache_hits["id"] == 3
        assert cm.cache_misses["id"] == 1


# ---------------------------------------------------------------------------
# CompsRecord
# ---------------------------------------------------------------------------

def _comp(**overrides):
    defaults = dict(
        source="ebay", listing_id="123", url="https://ebay.com/123",
        scraped_at="2025-01-01T00:00:00Z",
    )
    defaults.update(overrides)
    return CompsRecord(**defaults)


class TestCompsRecord:
    def test_minimal_construction(self):
        c = _comp()
        assert c.source == "ebay"
        assert c.status == "unknown"
        assert c.condition_grade == "unknown"
        assert c.quantity == 1
        assert c.is_bundle is False

    def test_full_construction(self):
        c = _comp(
            status="sold", sold_at="2025-01-02", title="Sony WH-1000XM4",
            condition_raw="Like New", condition_grade="like_new",
            item_price=199.99, shipping_price=0.0, total_price=199.99,
            total_price_usd=199.99, quantity=1, is_bundle=False,
            sold_indicator_text="SOLD", sold_price_evidence_text="$199.99",
            proof_confidence=0.9, text_relevance_score=0.85,
            image_similarity_score=0.7, final_match_score=0.8,
        )
        assert c.status == "sold"
        assert c.total_price == 199.99

    def test_score_clamped_to_0_1(self):
        c = _comp(proof_confidence=1.5, text_relevance_score=-0.3, final_match_score=2.0)
        assert c.proof_confidence == 1.0
        assert c.text_relevance_score == 0.0
        assert c.final_match_score == 1.0

    def test_invalid_source_rejected(self):
        with pytest.raises(ValidationError):
            _comp(source="walmart")

    def test_image_urls_default_empty(self):
        c = _comp()
        assert c.image_urls == []

    def test_query_context_optional(self):
        c = _comp(query_context="sony headphones")
        assert c.query_context == "sony headphones"


# ---------------------------------------------------------------------------
# PricingSummary
# ---------------------------------------------------------------------------

class TestPricingSummary:
    def test_defaults(self):
        ps = PricingSummary()
        assert ps.currency == "USD"
        assert ps.median is None
        assert ps.confidence == 0.0
        assert ps.confidence_label == "low"
        assert ps.low_evidence is True

    def test_confidence_clamped_high(self):
        ps = PricingSummary(confidence=1.5)
        assert ps.confidence == 1.0

    def test_confidence_clamped_low(self):
        ps = PricingSummary(confidence=-0.5)
        assert ps.confidence == 0.0

    def test_with_values(self):
        ps = PricingSummary(
            median=50.0, iqr=10.0, recommended=55.0,
            confidence=0.8, confidence_label="high", low_evidence=False,
        )
        assert ps.recommended == 55.0
        assert ps.confidence_label == "high"


# ---------------------------------------------------------------------------
# ListingJSON
# ---------------------------------------------------------------------------

class TestListingJSON:
    def test_minimal(self):
        lj = ListingJSON(
            title="Test", description="Desc", tags=["a"], materials=["b"], flaws=["c"],
        )
        assert lj.title == "Test"
        assert lj.category_hints == []

    def test_category_hints_preserved(self):
        lj = ListingJSON(
            title="T", description="D", tags=[], materials=[], flaws=[],
            category_hints=["Electronics", "Headphones"],
        )
        assert len(lj.category_hints) == 2


# ---------------------------------------------------------------------------
# Etsy constants
# ---------------------------------------------------------------------------

class TestEtsyConstants:
    def test_title_max(self):
        assert ETSY_TITLE_MAX == 140

    def test_tag_max_len(self):
        assert ETSY_TAG_MAX_LEN == 20

    def test_tag_count(self):
        assert ETSY_TAG_COUNT == 13


# ---------------------------------------------------------------------------
# RunResult
# ---------------------------------------------------------------------------

class TestRunResult:
    def test_minimal(self):
        rr = RunResult(run_id="abc")
        assert rr.run_id == "abc"
        assert rr.completed_e2e is False
        assert rr.error_stage is None
        assert rr.error_code is None
        assert rr.listing is None
        assert rr.json_valid is False
        assert rr.comps == []
        assert rr.id_candidates == []

    def test_defaults_sub_models(self):
        rr = RunResult(run_id="x")
        assert isinstance(rr.pricing, PricingSummary)
        assert isinstance(rr.timings, StageTimings)
        assert isinstance(rr.cost, CostMetrics)
        assert isinstance(rr.caps, CapsConfig)

    def test_error_stage_accepts_stage_name(self):
        rr = RunResult(run_id="x", error_stage=StageName.COMPS, error_code=ErrorCode.SCRAPER_TIMEOUT)
        assert rr.error_stage == "comps"
        assert rr.error_code == "scraper_timeout"

    def test_with_comps(self):
        comp = _comp()
        rr = RunResult(run_id="x", comps=[comp])
        assert len(rr.comps) == 1
        assert rr.comps[0].source == "ebay"

    def test_with_listing(self):
        listing = ListingJSON(
            title="T", description="D", tags=["t"] * 13, materials=["m"], flaws=["f"],
        )
        rr = RunResult(run_id="x", listing=listing)
        assert rr.listing is not None
        assert rr.listing.title == "T"

    def test_serialization_roundtrip(self):
        rr = RunResult(run_id="rt-1", completed_e2e=True, sold_comps_found=5, sold_comps_kept=3)
        data = rr.model_dump()
        rr2 = RunResult(**data)
        assert rr2.run_id == "rt-1"
        assert rr2.sold_comps_found == 5

    def test_json_roundtrip(self):
        rr = RunResult(run_id="json-1")
        json_str = rr.model_dump_json()
        rr2 = RunResult.model_validate_json(json_str)
        assert rr2.run_id == "json-1"
