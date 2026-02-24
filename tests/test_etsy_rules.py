"""Tests for fix_etsy_listing — Etsy constraint enforcement."""

import pytest

from src.core.models import ETSY_TAG_COUNT, ETSY_TAG_MAX_LEN, ETSY_TITLE_MAX, ListingJSON, RunResult
from src.core.schema import fix_etsy_listing


def _listing(**overrides):
    defaults = dict(
        title="Test Listing",
        description="A test description.",
        tags=["vintage", "retro", "cool"],
        materials=["leather"],
        flaws=["small scratch"],
        category_hints=["Accessories"],
    )
    defaults.update(overrides)
    return ListingJSON(**defaults)


# ---------------------------------------------------------------------------
# Title
# ---------------------------------------------------------------------------

class TestFixTitle:
    def test_title_stripped(self):
        fixed = fix_etsy_listing(_listing(title="  hello  "))
        assert fixed.title == "hello"

    def test_long_title_truncated_to_140(self):
        fixed = fix_etsy_listing(_listing(title="x" * 200))
        assert len(fixed.title) <= ETSY_TITLE_MAX

    def test_title_exactly_140_untouched(self):
        title = "a" * ETSY_TITLE_MAX
        fixed = fix_etsy_listing(_listing(title=title))
        assert fixed.title == title

    def test_whitespace_collapsed(self):
        fixed = fix_etsy_listing(_listing(title="hello   world   foo"))
        assert fixed.title == "hello world foo"

    def test_newlines_collapsed(self):
        fixed = fix_etsy_listing(_listing(title="hello\n\nworld"))
        assert fixed.title == "hello world"


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

class TestFixTags:
    def test_always_13_tags_from_short_list(self):
        fixed = fix_etsy_listing(_listing(tags=["one", "two"]))
        assert len(fixed.tags) == ETSY_TAG_COUNT

    def test_always_13_tags_from_long_list(self):
        fixed = fix_etsy_listing(_listing(tags=[f"tag{i}" for i in range(30)]))
        assert len(fixed.tags) == ETSY_TAG_COUNT

    def test_tags_truncated_to_20_chars(self):
        fixed = fix_etsy_listing(_listing(tags=["a" * 50] * 20))
        assert all(len(t) <= ETSY_TAG_MAX_LEN for t in fixed.tags)

    def test_empty_tags_stripped_and_padded(self):
        fixed = fix_etsy_listing(_listing(tags=["", "", "real"]))
        assert "real" in fixed.tags
        assert len(fixed.tags) == ETSY_TAG_COUNT

    def test_duplicate_tags_deduplicated_case_insensitive(self):
        fixed = fix_etsy_listing(_listing(tags=["Vintage", "vintage", "VINTAGE", "retro"]))
        lowered = [t.lower() for t in fixed.tags]
        assert lowered.count("vintage") == 1

    def test_zero_tags_padded(self):
        fixed = fix_etsy_listing(_listing(tags=[]))
        assert len(fixed.tags) == ETSY_TAG_COUNT
        assert fixed.tags[0] == "tag1"

    def test_exactly_13_unique_tags_preserved(self):
        tags = [f"unique{i}" for i in range(13)]
        fixed = fix_etsy_listing(_listing(tags=tags))
        assert fixed.tags == tags

    def test_whitespace_only_tags_skipped(self):
        fixed = fix_etsy_listing(_listing(tags=["  ", "\t", "valid"]))
        non_pad = [t for t in fixed.tags if not t.startswith("tag")]
        assert non_pad == ["valid"]


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

class TestFixMaterials:
    def test_empty_materials_becomes_unknown(self):
        fixed = fix_etsy_listing(_listing(materials=[]))
        assert fixed.materials == ["unknown"]

    def test_whitespace_only_materials_becomes_unknown(self):
        fixed = fix_etsy_listing(_listing(materials=["  ", "\t"]))
        assert fixed.materials == ["unknown"]

    def test_valid_materials_stripped(self):
        fixed = fix_etsy_listing(_listing(materials=[" cotton ", " silk "]))
        assert fixed.materials == ["cotton", "silk"]

    def test_single_material_preserved(self):
        fixed = fix_etsy_listing(_listing(materials=["gold"]))
        assert fixed.materials == ["gold"]


# ---------------------------------------------------------------------------
# Flaws
# ---------------------------------------------------------------------------

class TestFixFlaws:
    def test_empty_flaws_gets_default(self):
        fixed = fix_etsy_listing(_listing(flaws=[]))
        assert len(fixed.flaws) == 1
        assert "verify" in fixed.flaws[0].lower()

    def test_whitespace_only_flaws_gets_default(self):
        fixed = fix_etsy_listing(_listing(flaws=["  ", ""]))
        assert len(fixed.flaws) >= 1
        assert "verify" in fixed.flaws[0].lower()

    def test_real_flaws_stripped(self):
        fixed = fix_etsy_listing(_listing(flaws=[" small dent ", " crack "]))
        assert fixed.flaws == ["small dent", "crack"]


# ---------------------------------------------------------------------------
# Description
# ---------------------------------------------------------------------------

class TestFixDescription:
    def test_description_stripped(self):
        fixed = fix_etsy_listing(_listing(description="  some text  "))
        assert fixed.description == "some text"

    def test_empty_description_gets_default(self):
        fixed = fix_etsy_listing(_listing(description=""))
        assert fixed.description != ""
        assert "description" in fixed.description.lower() or "no " in fixed.description.lower()

    def test_whitespace_only_description_gets_default(self):
        fixed = fix_etsy_listing(_listing(description="   "))
        assert fixed.description != ""


# ---------------------------------------------------------------------------
# Category hints (passthrough)
# ---------------------------------------------------------------------------

class TestFixCategoryHints:
    def test_category_hints_preserved(self):
        fixed = fix_etsy_listing(_listing(category_hints=["Electronics", "Audio"]))
        assert fixed.category_hints == ["Electronics", "Audio"]

    def test_empty_category_hints_preserved(self):
        fixed = fix_etsy_listing(_listing(category_hints=[]))
        assert fixed.category_hints == []


# ---------------------------------------------------------------------------
# Integration: full fix pipeline
# ---------------------------------------------------------------------------

class TestFixIntegration:
    def test_worst_case_all_bad_fields(self):
        listing = ListingJSON(
            title="x" * 200,
            description="  ",
            tags=["a" * 50] * 20,
            materials=[],
            flaws=[],
            category_hints=[],
        )
        fixed = fix_etsy_listing(listing)
        assert len(fixed.title) <= ETSY_TITLE_MAX
        assert len(fixed.tags) == ETSY_TAG_COUNT
        assert all(len(t) <= ETSY_TAG_MAX_LEN for t in fixed.tags)
        assert len(fixed.materials) >= 1
        assert len(fixed.flaws) >= 1
        assert fixed.description.strip() != ""

    def test_idempotent(self):
        listing = _listing()
        first = fix_etsy_listing(listing)
        second = fix_etsy_listing(first)
        assert first.title == second.title
        assert first.tags == second.tags
        assert first.materials == second.materials
        assert first.flaws == second.flaws
        assert first.description == second.description

    def test_fixed_listing_passes_validation(self):
        from src.core.schema import validate_run_result  # noqa: F811

        listing = ListingJSON(
            title="x" * 200,
            description="",
            tags=["long" * 10] * 20,
            materials=[],
            flaws=[],
            category_hints=[],
        )
        fixed = fix_etsy_listing(listing)
        rr = RunResult(
            run_id="fix-test",
            listing=fixed,
            completed_e2e=True,
            sold_comps_found=5,
            sold_comps_kept=3,
        )
        ok, errs = validate_run_result(rr)
        assert ok is True, errs
