"""Tests for src.normalize.bundle — bundle / lot / set detection."""

from __future__ import annotations

import pytest

from src.core.models import CompsRecord
from src.normalize.bundle import BundleResult, detect_bundle, tag_bundle, tag_bundles


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _comp(**overrides) -> CompsRecord:
    defaults = {
        "source": "ebay",
        "listing_id": "1",
        "url": "https://example.com/1",
        "scraped_at": "2025-01-01T00:00:00Z",
    }
    defaults.update(overrides)
    return CompsRecord(**defaults)


# ---------------------------------------------------------------------------
# Keyword detection – lots
# ---------------------------------------------------------------------------


class TestLotKeyword:
    def test_lot_of_n(self) -> None:
        r = detect_bundle("Lot of 5 Vintage Pyrex Bowls")
        assert r.is_bundle is True
        assert r.quantity == 5
        assert r.sale_type == "lot"

    def test_n_lot(self) -> None:
        r = detect_bundle("3-lot vintage plates")
        assert r.is_bundle is True
        assert r.quantity == 3
        assert r.sale_type == "lot"

    def test_standalone_lot(self) -> None:
        r = detect_bundle("Vintage Pyrex LOT")
        assert r.is_bundle is True
        assert r.sale_type == "lot"

    def test_lot_number_false_positive(self) -> None:
        r = detect_bundle("Lot #123 Antique Vase")
        assert r.is_bundle is False

    def test_catalog_lot_false_positive(self) -> None:
        r = detect_bundle("Lot 20241 Painting")
        assert r.is_bundle is False


# ---------------------------------------------------------------------------
# Keyword detection – sets
# ---------------------------------------------------------------------------


class TestSetKeyword:
    def test_set_of_n(self) -> None:
        r = detect_bundle("Set of 4 Dinner Plates")
        assert r.is_bundle is True
        assert r.quantity == 4
        assert r.sale_type == "set"

    def test_n_piece_set(self) -> None:
        r = detect_bundle("5-piece set of tools")
        assert r.is_bundle is True
        assert r.quantity == 5
        assert r.sale_type == "set"

    def test_standalone_set(self) -> None:
        r = detect_bundle("Tea Set Vintage")
        assert r.is_bundle is True
        assert r.sale_type == "set"

    def test_setting_false_positive(self) -> None:
        r = detect_bundle("Diamond Setting Ring")
        assert r.is_bundle is False

    def test_sunset_false_positive(self) -> None:
        r = detect_bundle("Beautiful Sunset Painting")
        assert r.is_bundle is False

    def test_offset_false_positive(self) -> None:
        r = detect_bundle("Offset Printing Press")
        assert r.is_bundle is False

    def test_reset_false_positive(self) -> None:
        r = detect_bundle("Factory Reset iPhone")
        assert r.is_bundle is False

    def test_closet_false_positive(self) -> None:
        r = detect_bundle("Closet Organizer Shelf")
        assert r.is_bundle is False

    def test_upset_false_positive(self) -> None:
        r = detect_bundle("Don't Be Upset Book")
        assert r.is_bundle is False


# ---------------------------------------------------------------------------
# Keyword detection – bundles
# ---------------------------------------------------------------------------


class TestBundleKeyword:
    def test_bundle_of_n(self) -> None:
        r = detect_bundle("Bundle of 10 Kids Books")
        assert r.is_bundle is True
        assert r.quantity == 10
        assert r.sale_type == "bundle"

    def test_n_bundle(self) -> None:
        r = detect_bundle("7-bundle vintage scarves")
        assert r.is_bundle is True
        assert r.quantity == 7
        assert r.sale_type == "bundle"

    def test_standalone_bundle(self) -> None:
        r = detect_bundle("Clothing Bundle Women's")
        assert r.is_bundle is True
        assert r.sale_type == "bundle"


# ---------------------------------------------------------------------------
# Keyword detection – packs
# ---------------------------------------------------------------------------


class TestPackKeyword:
    def test_pack_of_n(self) -> None:
        r = detect_bundle("Pack of 6 Socks")
        assert r.is_bundle is True
        assert r.quantity == 6
        assert r.sale_type == "pack"

    def test_n_pack(self) -> None:
        r = detect_bundle("3-pack cotton socks")
        assert r.is_bundle is True
        assert r.quantity == 3
        assert r.sale_type == "pack"


# ---------------------------------------------------------------------------
# Keyword detection – pairs
# ---------------------------------------------------------------------------


class TestPairKeyword:
    def test_pair(self) -> None:
        r = detect_bundle("Pair of Vintage Candlesticks")
        assert r.is_bundle is True
        assert r.quantity == 2
        assert r.sale_type == "pair"

    def test_pairs_plural(self) -> None:
        r = detect_bundle("2 Pairs of Earrings")
        assert r.is_bundle is True
        assert r.sale_type == "pair"


# ---------------------------------------------------------------------------
# Keyword detection – collection
# ---------------------------------------------------------------------------


class TestCollectionKeyword:
    def test_collection_of_n(self) -> None:
        r = detect_bundle("Collection of 12 Stamps")
        assert r.is_bundle is True
        assert r.quantity == 12
        assert r.sale_type == "collection"

    def test_standalone_collection(self) -> None:
        r = detect_bundle("Vinyl Record Collection")
        assert r.is_bundle is True
        assert r.sale_type == "collection"


# ---------------------------------------------------------------------------
# Special quantity words (dozen, gross)
# ---------------------------------------------------------------------------


class TestSpecialQuantityWords:
    def test_dozen(self) -> None:
        r = detect_bundle("A dozen vintage buttons")
        assert r.is_bundle is True
        assert r.quantity == 12
        assert r.sale_type == "multi"

    def test_gross(self) -> None:
        r = detect_bundle("Gross of beads")
        assert r.is_bundle is True
        assert r.quantity == 144
        assert r.sale_type == "multi"


# ---------------------------------------------------------------------------
# Quantity-only patterns (no keyword)
# ---------------------------------------------------------------------------


class TestQuantityOnlyPatterns:
    def test_x_suffix(self) -> None:
        r = detect_bundle("Phone case x3")
        assert r.is_bundle is True
        assert r.quantity == 3

    def test_x_prefix(self) -> None:
        r = detect_bundle("3x Vintage mugs")
        assert r.is_bundle is True
        assert r.quantity == 3

    def test_qty_keyword(self) -> None:
        r = detect_bundle("Beads qty 50")
        assert r.is_bundle is True
        assert r.quantity == 50

    def test_qty_colon(self) -> None:
        r = detect_bundle("Craft supplies qty:12")
        assert r.is_bundle is True
        assert r.quantity == 12

    def test_n_pcs(self) -> None:
        r = detect_bundle("5 pcs rubber ducks")
        assert r.is_bundle is True
        assert r.quantity == 5

    def test_n_pieces(self) -> None:
        r = detect_bundle("8 pieces vintage glass")
        assert r.is_bundle is True
        assert r.quantity == 8

    def test_n_count(self) -> None:
        r = detect_bundle("10 count markers")
        assert r.is_bundle is True
        assert r.quantity == 10

    def test_parenthesized_qty(self) -> None:
        r = detect_bundle("Vintage plates (4)")
        assert r.is_bundle is True
        assert r.quantity == 4


# ---------------------------------------------------------------------------
# Non-bundle (negative cases)
# ---------------------------------------------------------------------------


class TestNonBundle:
    @pytest.mark.parametrize(
        "title",
        [
            "Apple AirPods Pro 2nd Gen",
            "Nike Air Max 90 Size 10",
            "Vintage Pyrex 401 Mixing Bowl",
            "iPhone 14 Pro Max 256GB",
            "Sony WH-1000XM5 Headphones",
            "Single Vintage Plate",
        ],
    )
    def test_single_items(self, title: str) -> None:
        r = detect_bundle(title)
        assert r.is_bundle is False
        assert r.quantity == 1
        assert r.sale_type == "single"


# ---------------------------------------------------------------------------
# existing_quantity parameter
# ---------------------------------------------------------------------------


class TestExistingQuantity:
    def test_existing_qty_gt_1(self) -> None:
        r = detect_bundle("Some random item", existing_quantity=5)
        assert r.is_bundle is True
        assert r.quantity == 5
        assert r.sale_type == "multi"

    def test_existing_qty_1_no_keyword(self) -> None:
        r = detect_bundle("Single item", existing_quantity=1)
        assert r.is_bundle is False

    def test_existing_qty_overrides_title(self) -> None:
        r = detect_bundle("Lot of 3", existing_quantity=10)
        assert r.quantity == 10


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_empty_title(self) -> None:
        r = detect_bundle("")
        assert r.is_bundle is False
        assert r.quantity == 1
        assert r.sale_type == "single"

    def test_whitespace_title(self) -> None:
        r = detect_bundle("   ")
        assert r.is_bundle is False

    def test_case_insensitive(self) -> None:
        r = detect_bundle("LOT OF 3 ITEMS")
        assert r.is_bundle is True
        assert r.quantity == 3

    def test_return_type_is_frozen(self) -> None:
        r = detect_bundle("Lot of 3")
        with pytest.raises(AttributeError):
            r.is_bundle = False  # type: ignore[misc]

    def test_return_type(self) -> None:
        r = detect_bundle("Set of 5 mugs")
        assert isinstance(r, BundleResult)


# ---------------------------------------------------------------------------
# tag_bundle (single CompsRecord)
# ---------------------------------------------------------------------------


class TestTagBundle:
    def test_updates_bundle_fields(self) -> None:
        c = _comp(title="Lot of 5 Bowls")
        result = tag_bundle(c)
        assert result is c
        assert c.is_bundle is True
        assert c.quantity == 5
        assert c.sale_type == "lot"

    def test_non_bundle_stays_single(self) -> None:
        c = _comp(title="Single Mug")
        tag_bundle(c)
        assert c.is_bundle is False
        assert c.quantity == 1
        assert c.sale_type == "single"

    def test_preserves_other_fields(self) -> None:
        c = _comp(
            title="Bundle of 4 Plates",
            listing_id="z99",
            total_price=25.0,
            condition_raw="Good",
        )
        tag_bundle(c)
        assert c.listing_id == "z99"
        assert c.total_price == 25.0
        assert c.condition_raw == "Good"
        assert c.is_bundle is True

    def test_existing_quantity_from_record(self) -> None:
        c = _comp(title="Random item", quantity=3)
        tag_bundle(c)
        assert c.is_bundle is True
        assert c.quantity == 3


# ---------------------------------------------------------------------------
# tag_bundles (batch)
# ---------------------------------------------------------------------------


class TestTagBundles:
    def test_tags_all(self) -> None:
        comps = [
            _comp(title="Lot of 5 Bowls", listing_id="a"),
            _comp(title="Single Mug", listing_id="b"),
            _comp(title="3-pack Socks", listing_id="c"),
        ]
        result = tag_bundles(comps)
        assert result is comps
        assert comps[0].is_bundle is True
        assert comps[0].quantity == 5
        assert comps[1].is_bundle is False
        assert comps[2].is_bundle is True
        assert comps[2].quantity == 3

    def test_empty_list(self) -> None:
        assert tag_bundles([]) == []
