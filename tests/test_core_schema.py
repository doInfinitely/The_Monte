"""Tests for src.core.schema — validate_run_result and _validate_listing."""

import pytest

from src.core.models import (
    CapsConfig,
    CompsRecord,
    ListingJSON,
    PricingSummary,
    RunResult,
)
from src.core.schema import validate_run_result


def _good_listing(**overrides):
    defaults = dict(
        title="Vintage Sony WH-1000XM4 Headphones",
        description="Great condition wireless headphones with ANC.",
        tags=[f"tag{i}" for i in range(13)],
        materials=["plastic", "metal"],
        flaws=["Minor scratches on ear cups"],
    )
    defaults.update(overrides)
    return ListingJSON(**defaults)


def _good_run(**overrides):
    defaults = dict(
        run_id="test-run",
        listing=_good_listing(),
        pricing=PricingSummary(median=50.0, confidence=0.8),
        completed_e2e=True,
        sold_comps_found=10,
        sold_comps_kept=5,
    )
    defaults.update(overrides)
    return RunResult(**defaults)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

class TestValidateRunResultHappy:
    def test_good_run_is_valid(self):
        rr = _good_run()
        ok, errs = validate_run_result(rr)
        assert ok is True, errs
        assert errs == []

    def test_json_valid_set_true_on_good_listing(self):
        rr = _good_run()
        validate_run_result(rr)
        assert rr.json_valid is True


# ---------------------------------------------------------------------------
# Missing listing / pricing
# ---------------------------------------------------------------------------

class TestMissingFields:
    def test_missing_listing(self):
        rr = RunResult(run_id="x")
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert "missing listing" in errs

    def test_completed_e2e_but_no_listing(self):
        rr = RunResult(run_id="x", completed_e2e=True)
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("completed_e2e" in e for e in errs)


# ---------------------------------------------------------------------------
# Caps violations
# ---------------------------------------------------------------------------

class TestCapsViolations:
    def test_sold_comps_kept_exceeds_max(self):
        rr = _good_run(
            sold_comps_kept=25,
            sold_comps_found=30,
            caps=CapsConfig(max_comps_kept=20),
        )
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("sold_comps_kept" in e and "max_comps_kept" in e for e in errs)

    def test_image_compares_exceeds_max(self):
        rr = _good_run(
            image_compares=12,
            caps=CapsConfig(max_image_compares=8),
        )
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("image_compares" in e for e in errs)

    def test_kept_exceeds_found(self):
        rr = _good_run(sold_comps_found=3, sold_comps_kept=5)
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("sold_comps_kept" in e and "sold_comps_found" in e for e in errs)


# ---------------------------------------------------------------------------
# Listing validation via validate_run_result
# ---------------------------------------------------------------------------

class TestListingValidation:
    def test_empty_title_invalid(self):
        rr = _good_run(listing=_good_listing(title=""))
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("title" in e for e in errs)

    def test_title_too_long_invalid(self):
        rr = _good_run(listing=_good_listing(title="x" * 200))
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("title too long" in e for e in errs)

    def test_wrong_tag_count_invalid(self):
        rr = _good_run(listing=_good_listing(tags=["a", "b"]))
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("13 tags" in e for e in errs)

    def test_tag_too_long_invalid(self):
        rr = _good_run(listing=_good_listing(tags=["x" * 30] + [f"t{i}" for i in range(12)]))
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("tag[0]" in e for e in errs)

    def test_empty_materials_invalid(self):
        rr = _good_run(listing=_good_listing(materials=[]))
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("materials" in e for e in errs)

    def test_empty_description_invalid(self):
        rr = _good_run(listing=_good_listing(description="   "))
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert any("description" in e for e in errs)

    def test_json_valid_false_on_bad_listing(self):
        rr = _good_run(listing=_good_listing(title=""))
        validate_run_result(rr)
        assert rr.json_valid is False

    def test_exactly_13_tags_20_chars_passes(self):
        tags = [f"{'a' * 20}"] + [f"tag{i:02d}" for i in range(12)]
        assert len(tags) == 13
        rr = _good_run(listing=_good_listing(tags=tags))
        ok, errs = validate_run_result(rr)
        assert ok is True, errs


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_zero_comps_valid_when_caps_zero(self):
        rr = _good_run(
            sold_comps_found=0,
            sold_comps_kept=0,
            caps=CapsConfig(max_text_comps_fetched=0, max_comps_kept=0, max_image_compares=0),
        )
        ok, errs = validate_run_result(rr)
        assert ok is True, errs

    def test_multiple_errors_accumulated(self):
        rr = RunResult(
            run_id="multi-err",
            completed_e2e=True,
            sold_comps_found=2,
            sold_comps_kept=5,
            image_compares=20,
        )
        ok, errs = validate_run_result(rr)
        assert ok is False
        assert len(errs) >= 3
