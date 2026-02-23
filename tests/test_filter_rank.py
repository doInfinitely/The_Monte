"""Tests for the filter + rank pipeline (Role 13).

Covers:
  - Sold-status filtering
  - Bundle removal integration
  - Exact and fuzzy deduplication integration
  - Relevance scoring integration
  - Deterministic ordering
  - Cap enforcement
  - min_score threshold
  - Edge cases (empty, all bundles, all duplicates, etc.)
"""

from datetime import datetime, timezone

import pytest

from src.core.models import CapsConfig, CompsRecord
from src.normalize.filter_rank import filter_and_rank

NOW = datetime.now(timezone.utc).isoformat()


def _comp(
    listing_id: str = "1",
    source: str = "ebay",
    title: str = "Sony WH-1000XM4 Wireless Headphones",
    status: str = "sold",
    total_price: float = 50.0,
    item_price: float = 50.0,
    is_bundle: bool = False,
    quantity: int = 1,
    proof_confidence: float = 0.5,
    **kwargs,
) -> CompsRecord:
    return CompsRecord(
        source=source,
        listing_id=listing_id,
        url=f"https://{source}.com/{listing_id}",
        status=status,
        scraped_at=NOW,
        title=title,
        total_price=total_price,
        item_price=item_price,
        is_bundle=is_bundle,
        quantity=quantity,
        proof_confidence=proof_confidence,
        **kwargs,
    )


CAPS_DEFAULT = CapsConfig(max_comps_kept=20)


class TestSoldFilter:
    def test_only_sold_kept(self):
        comps = [
            _comp(listing_id="1", status="sold"),
            _comp(listing_id="2", status="active"),
            _comp(listing_id="3", status="unknown"),
            _comp(listing_id="4", status="sold"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        assert len(kept) == 2
        assert all(c.status == "sold" for c in kept)

    def test_no_sold_returns_empty(self):
        comps = [
            _comp(listing_id="1", status="active"),
            _comp(listing_id="2", status="unknown"),
        ]
        assert filter_and_rank(comps, CAPS_DEFAULT) == []

    def test_empty_input(self):
        assert filter_and_rank([], CAPS_DEFAULT) == []


class TestBundleRemoval:
    def test_bundles_removed(self):
        comps = [
            _comp(listing_id="1", title="Sony WH-1000XM4 Headphones"),
            _comp(listing_id="2", title="Lot of 5 Vintage Pyrex Bowls"),
            _comp(listing_id="3", title="Bundle of 3 Nintendo Games"),
            _comp(listing_id="4", title="Sony WH-1000XM5 Headphones"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        ids = {c.listing_id for c in kept}
        assert "1" in ids
        assert "4" in ids
        assert "2" not in ids
        assert "3" not in ids

    def test_bundle_removal_disabled(self):
        comps = [
            _comp(listing_id="1", title="Lot of 5 Vintage Pyrex Bowls"),
            _comp(listing_id="2", title="Sony Headphones"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT, remove_bundles=False)
        assert len(kept) == 2

    def test_all_bundles_returns_empty(self):
        comps = [
            _comp(listing_id="1", title="Lot of 5 items"),
            _comp(listing_id="2", title="Bundle of 3 things"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        assert kept == []


class TestDeduplication:
    def test_exact_dupes_removed(self):
        comps = [
            _comp(listing_id="1", source="ebay", proof_confidence=0.9),
            _comp(listing_id="1", source="ebay", proof_confidence=0.3),
            _comp(listing_id="2", source="ebay"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        assert len(kept) == 2
        ebay_1 = [c for c in kept if c.listing_id == "1"][0]
        assert ebay_1.proof_confidence == 0.9

    def test_fuzzy_dedupe_off_by_default(self):
        comps = [
            _comp(listing_id="1", source="ebay", title="Sony WH-1000XM4 Wireless Headphones", total_price=50.0),
            _comp(listing_id="1", source="mercari", title="Sony WH-1000XM4 Wireless Headphones", total_price=50.0),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        assert len(kept) == 2

    def test_fuzzy_dedupe_when_enabled(self):
        comps = [
            _comp(listing_id="1", source="ebay", title="Sony WH-1000XM4 Wireless Headphones", total_price=50.0, proof_confidence=0.9),
            _comp(listing_id="1", source="mercari", title="Sony WH-1000XM4 Wireless Headphones", total_price=50.0, proof_confidence=0.3),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT, fuzzy_dedupe=True)
        assert len(kept) == 1
        assert kept[0].proof_confidence == 0.9


class TestScoring:
    def test_scoring_with_query(self):
        comps = [
            _comp(listing_id="1", title="Sony WH-1000XM4 Wireless Headphones"),
            _comp(listing_id="2", title="Bose QC45 Noise Cancelling Headphones"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT, query="Sony WH-1000XM4")
        assert kept[0].listing_id == "1"
        assert kept[0].text_relevance_score > 0.0
        assert kept[0].final_match_score > kept[1].final_match_score

    def test_no_query_preserves_existing_scores(self):
        comps = [
            _comp(listing_id="1", title="A"),
            _comp(listing_id="2", title="B"),
        ]
        comps[0].final_match_score = 0.9
        comps[1].final_match_score = 0.1
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        assert kept[0].listing_id == "1"
        assert kept[0].final_match_score == 0.9

    def test_min_score_filter(self):
        comps = [
            _comp(listing_id="1", title="Sony WH-1000XM4 Wireless Headphones"),
            _comp(listing_id="2", title="Completely Unrelated Vintage Teapot Ceramic"),
        ]
        kept = filter_and_rank(
            comps, CAPS_DEFAULT, query="Sony WH-1000XM4 Headphones", min_score=0.5
        )
        assert all(c.final_match_score >= 0.5 for c in kept)

    def test_min_score_ignored_without_query(self):
        comps = [
            _comp(listing_id="1"),
            _comp(listing_id="2"),
        ]
        comps[0].final_match_score = 0.01
        comps[1].final_match_score = 0.01
        kept = filter_and_rank(comps, CAPS_DEFAULT, min_score=0.5)
        assert len(kept) == 2


class TestDeterministicOrdering:
    def test_sorted_by_score_descending(self):
        comps = [
            _comp(listing_id="1", title="Bose QC45"),
            _comp(listing_id="2", title="Sony WH-1000XM4"),
            _comp(listing_id="3", title="Sony WH-1000XM4 Headphones"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT, query="Sony WH-1000XM4 Headphones")
        scores = [c.final_match_score for c in kept]
        assert scores == sorted(scores, reverse=True)

    def test_tiebreaker_by_source_and_id(self):
        """Same score → sorted by (source, listing_id) ascending."""
        comps = [
            _comp(listing_id="b", source="mercari", title="Item"),
            _comp(listing_id="a", source="ebay", title="Item"),
            _comp(listing_id="c", source="ebay", title="Item"),
        ]
        kept = filter_and_rank(comps, CAPS_DEFAULT, query="Item")
        ids_and_sources = [(c.source, c.listing_id) for c in kept]
        assert ids_and_sources == sorted(ids_and_sources)


class TestCapEnforcement:
    def test_respects_max_comps_kept(self):
        comps = [_comp(listing_id=str(i)) for i in range(50)]
        kept = filter_and_rank(comps, CapsConfig(max_comps_kept=7))
        assert len(kept) == 7

    def test_fewer_than_cap_returns_all(self):
        comps = [_comp(listing_id=str(i)) for i in range(3)]
        kept = filter_and_rank(comps, CapsConfig(max_comps_kept=20))
        assert len(kept) == 3


class TestIncludedInStats:
    def test_kept_comps_marked_included(self):
        comps = [_comp(listing_id=str(i)) for i in range(5)]
        kept = filter_and_rank(comps, CAPS_DEFAULT)
        assert all(c.included_in_stats for c in kept)

    def test_excluded_comps_not_marked(self):
        comps = [_comp(listing_id=str(i)) for i in range(10)]
        caps = CapsConfig(max_comps_kept=3)
        kept = filter_and_rank(comps, caps)
        kept_ids = {c.listing_id for c in kept}
        for c in comps:
            if c.listing_id not in kept_ids:
                assert not c.included_in_stats

    def test_previous_included_flag_cleared(self):
        comps = [
            _comp(listing_id="1", status="active"),
            _comp(listing_id="2", status="sold"),
        ]
        comps[0].included_in_stats = True
        filter_and_rank(comps, CAPS_DEFAULT)
        assert not comps[0].included_in_stats
        assert comps[1].included_in_stats


class TestFullPipeline:
    def test_end_to_end(self):
        """Pipeline: 8 comps → sold filter → bundle removal → dedupe → score → cap."""
        comps = [
            _comp(listing_id="1", source="ebay", title="Sony WH-1000XM4 Headphones", total_price=250.0, proof_confidence=0.9),
            _comp(listing_id="2", source="ebay", title="Lot of 3 Sony Headphones", total_price=500.0),
            _comp(listing_id="1", source="ebay", title="Sony WH-1000XM4 Headphones", total_price=250.0, proof_confidence=0.4),
            _comp(listing_id="3", source="mercari", title="Sony WH-1000XM4 Wireless Headphones Black", total_price=230.0),
            _comp(listing_id="4", source="poshmark", title="Bose QC45 Noise Cancelling", total_price=200.0),
            _comp(listing_id="5", source="ebay", title="Apple AirPods Max", total_price=400.0, status="active"),
            _comp(listing_id="6", source="ebay", title="Set of 4 JBL Speakers", total_price=600.0),
            _comp(listing_id="7", source="poshmark", title="Sony WH-1000XM5 Over-Ear Headphones", total_price=280.0),
        ]
        caps = CapsConfig(max_comps_kept=10)
        kept = filter_and_rank(comps, caps, query="Sony WH-1000XM4 Headphones")

        assert len(kept) <= 10
        assert all(c.status == "sold" for c in kept)
        assert all(not c.is_bundle for c in kept)
        assert all(c.included_in_stats for c in kept)

        kept_ids = [(c.source, c.listing_id) for c in kept]
        assert len(kept_ids) == len(set(kept_ids))

        scores = [c.final_match_score for c in kept]
        assert scores == sorted(scores, reverse=True)

        assert ("ebay", "2") not in kept_ids   # bundle
        assert ("ebay", "6") not in kept_ids   # bundle
        assert ("ebay", "5") not in kept_ids   # active, not sold

        ebay_1_count = sum(1 for s, i in kept_ids if s == "ebay" and i == "1")
        assert ebay_1_count == 1
