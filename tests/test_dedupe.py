"""Tests for src/normalize/dedupe — Role 11."""

from datetime import datetime, timezone

import pytest

from src.core.models import CompsRecord
from src.normalize.dedupe import (
    dedupe,
    dedupe_exact,
    dedupe_fuzzy_title,
    _normalize_title,
    _pick_better,
    _prices_close,
    _title_similarity,
)


def _make(
    source="ebay",
    listing_id="1",
    title="Widget",
    total_price=10.0,
    proof_confidence=0.9,
    item_price=None,
    shipping_price=None,
    url="https://example.com/1",
) -> CompsRecord:
    return CompsRecord(
        source=source,
        listing_id=listing_id,
        url=url,
        title=title,
        total_price=total_price,
        proof_confidence=proof_confidence,
        item_price=item_price,
        shipping_price=shipping_price,
        scraped_at=datetime.now(timezone.utc).isoformat(),
    )


# ── _normalize_title ─────────────────────────────────────────────────


class TestNormalizeTitle:
    def test_lowercases(self):
        assert _normalize_title("HELLO World") == "hello world"

    def test_strips_accents(self):
        assert _normalize_title("café résumé") == "cafe resume"

    def test_collapses_whitespace(self):
        assert _normalize_title("  a   b  ") == "a b"

    def test_drops_punctuation(self):
        assert _normalize_title("item (new!) #42") == "item new 42"

    def test_empty_string(self):
        assert _normalize_title("") == ""


# ── _pick_better ─────────────────────────────────────────────────────


class TestPickBetter:
    def test_higher_confidence_wins(self):
        a = _make(proof_confidence=0.5)
        b = _make(proof_confidence=0.9)
        assert _pick_better(a, b) is b

    def test_equal_confidence_more_prices_wins(self):
        a = _make(proof_confidence=0.7, item_price=5.0, shipping_price=2.0)
        b = _make(proof_confidence=0.7, item_price=None)
        assert _pick_better(a, b) is a

    def test_identical_returns_first(self):
        a = _make(proof_confidence=0.7)
        b = _make(proof_confidence=0.7)
        assert _pick_better(a, b) is a


# ── _prices_close ────────────────────────────────────────────────────


class TestPricesClose:
    def test_within_tolerance(self):
        a = _make(total_price=100.0)
        b = _make(total_price=105.0)
        assert _prices_close(a, b, tolerance=0.10) is True

    def test_outside_tolerance(self):
        a = _make(total_price=100.0)
        b = _make(total_price=120.0)
        assert _prices_close(a, b, tolerance=0.10) is False

    def test_none_price_treated_as_close(self):
        a = _make(total_price=None)
        b = _make(total_price=50.0)
        assert _prices_close(a, b) is True

    def test_both_zero(self):
        a = _make(total_price=0.0)
        b = _make(total_price=0.0)
        assert _prices_close(a, b) is True

    def test_exact_match(self):
        a = _make(total_price=42.0)
        b = _make(total_price=42.0)
        assert _prices_close(a, b) is True


# ── _title_similarity ────────────────────────────────────────────────


class TestTitleSimilarity:
    def test_identical(self):
        assert _title_similarity("foo bar", "foo bar") == 1.0

    def test_empty_returns_zero(self):
        assert _title_similarity("", "foo") == 0.0
        assert _title_similarity("foo", "") == 0.0

    def test_similar_above_threshold(self):
        sim = _title_similarity(
            "vintage brass desk lamp", "vintage brass desk light"
        )
        assert sim > 0.7

    def test_dissimilar_below_threshold(self):
        sim = _title_similarity("red sneakers size 10", "blue ceramic vase")
        assert sim < 0.4


# ── dedupe_exact ─────────────────────────────────────────────────────


class TestDedupeExact:
    def test_no_duplicates(self):
        comps = [_make(listing_id="1"), _make(listing_id="2")]
        assert len(dedupe_exact(comps)) == 2

    def test_removes_same_source_same_id(self):
        comps = [
            _make(listing_id="1", proof_confidence=0.5),
            _make(listing_id="1", proof_confidence=0.9),
        ]
        result = dedupe_exact(comps)
        assert len(result) == 1
        assert result[0].proof_confidence == 0.9

    def test_different_sources_same_id_kept(self):
        comps = [
            _make(source="ebay", listing_id="1"),
            _make(source="mercari", listing_id="1"),
        ]
        assert len(dedupe_exact(comps)) == 2

    def test_preserves_order(self):
        comps = [
            _make(listing_id="a", title="first"),
            _make(listing_id="b", title="second"),
            _make(listing_id="c", title="third"),
        ]
        result = dedupe_exact(comps)
        assert [r.title for r in result] == ["first", "second", "third"]

    def test_empty_input(self):
        assert dedupe_exact([]) == []

    def test_single_record(self):
        comps = [_make()]
        assert len(dedupe_exact(comps)) == 1

    def test_triple_duplicate_keeps_best(self):
        comps = [
            _make(listing_id="x", proof_confidence=0.3),
            _make(listing_id="x", proof_confidence=0.8),
            _make(listing_id="x", proof_confidence=0.5),
        ]
        result = dedupe_exact(comps)
        assert len(result) == 1
        assert result[0].proof_confidence == 0.8


# ── dedupe_fuzzy_title ───────────────────────────────────────────────


class TestDedupeFuzzyTitle:
    def test_cross_source_similar_title_removed(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Vintage Brass Desk Lamp 1960s", total_price=45.0, proof_confidence=0.9),
            _make(source="mercari", listing_id="2", title="Vintage Brass Desk Lamp 1960s", total_price=44.0, proof_confidence=0.5),
        ]
        result = dedupe_fuzzy_title(comps, title_threshold=0.85)
        assert len(result) == 1
        assert result[0].source == "ebay"  # higher confidence wins

    def test_same_source_not_compared(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Brass Lamp"),
            _make(source="ebay", listing_id="2", title="Brass Lamp"),
        ]
        result = dedupe_fuzzy_title(comps, title_threshold=0.85)
        assert len(result) == 2

    def test_different_prices_not_merged(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Brass Lamp", total_price=50.0),
            _make(source="mercari", listing_id="2", title="Brass Lamp", total_price=200.0),
        ]
        result = dedupe_fuzzy_title(comps, title_threshold=0.85, price_tolerance=0.10)
        assert len(result) == 2

    def test_threshold_zero_disables(self):
        comps = [
            _make(source="ebay", title="Same"),
            _make(source="mercari", title="Same"),
        ]
        result = dedupe_fuzzy_title(comps, title_threshold=0)
        assert len(result) == 2

    def test_dissimilar_titles_kept(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Red Nike Shoes Size 10"),
            _make(source="mercari", listing_id="2", title="Blue Ceramic Vase Large"),
        ]
        result = dedupe_fuzzy_title(comps, title_threshold=0.85)
        assert len(result) == 2

    def test_empty_input(self):
        assert dedupe_fuzzy_title([]) == []

    def test_three_sources_cross_dedup(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Antique Silver Spoon Set", total_price=30.0, proof_confidence=0.95),
            _make(source="mercari", listing_id="2", title="Antique Silver Spoon Set", total_price=30.0, proof_confidence=0.7),
            _make(source="poshmark", listing_id="3", title="Antique Silver Spoon Set", total_price=31.0, proof_confidence=0.6),
        ]
        result = dedupe_fuzzy_title(comps, title_threshold=0.85)
        assert len(result) == 1
        assert result[0].source == "ebay"


# ── dedupe (combined pipeline) ───────────────────────────────────────


class TestDedupe:
    def test_exact_only_by_default(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Same Title", proof_confidence=0.3),
            _make(source="ebay", listing_id="1", title="Same Title", proof_confidence=0.9),
            _make(source="mercari", listing_id="2", title="Same Title", total_price=10.0),
        ]
        result = dedupe(comps)
        assert len(result) == 2

    def test_fuzzy_enabled(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Same Title", total_price=10.0, proof_confidence=0.9),
            _make(source="ebay", listing_id="1", title="Same Title", total_price=10.0, proof_confidence=0.3),
            _make(source="mercari", listing_id="2", title="Same Title", total_price=10.0, proof_confidence=0.5),
        ]
        result = dedupe(comps, fuzzy=True, title_threshold=0.85)
        assert len(result) == 1
        assert result[0].proof_confidence == 0.9

    def test_does_not_mutate_input(self):
        comps = [
            _make(listing_id="1", proof_confidence=0.3),
            _make(listing_id="1", proof_confidence=0.9),
        ]
        original_len = len(comps)
        dedupe(comps)
        assert len(comps) == original_len

    def test_all_unique(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Alpha"),
            _make(source="mercari", listing_id="2", title="Beta"),
            _make(source="poshmark", listing_id="3", title="Gamma"),
        ]
        result = dedupe(comps, fuzzy=True)
        assert len(result) == 3

    def test_custom_thresholds(self):
        comps = [
            _make(source="ebay", listing_id="1", title="Widget A", total_price=10.0),
            _make(source="mercari", listing_id="2", title="Widget B", total_price=10.0),
        ]
        loose = dedupe(comps, fuzzy=True, title_threshold=0.5)
        strict = dedupe(comps, fuzzy=True, title_threshold=0.99)
        assert len(strict) >= len(loose)
