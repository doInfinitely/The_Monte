"""Tests for src/normalize/price — price parsing and normalization."""

from __future__ import annotations

import pytest
from src.normalize.price import (
    ParsedPrice,
    detect_currency,
    normalize_comp_price,
    normalize_comps_prices,
    parse_price_text,
    to_usd,
)
from src.core.models import CompsRecord


# ---------------------------------------------------------------------------
# detect_currency
# ---------------------------------------------------------------------------

class TestDetectCurrency:
    def test_usd_dollar_sign(self):
        assert detect_currency("$29.99") == "USD"

    def test_gbp(self):
        assert detect_currency("£15.00") == "GBP"

    def test_eur(self):
        assert detect_currency("€50.00") == "EUR"

    def test_jpy(self):
        assert detect_currency("¥3000") == "JPY"

    def test_cad_prefix(self):
        assert detect_currency("C$45.00") == "CAD"

    def test_aud_prefix(self):
        assert detect_currency("AU$35.00") == "AUD"

    def test_code_in_text(self):
        assert detect_currency("45.00 CAD") == "CAD"

    def test_default_usd(self):
        assert detect_currency("29.99") == "USD"

    def test_empty(self):
        assert detect_currency("") == "USD"


# ---------------------------------------------------------------------------
# to_usd
# ---------------------------------------------------------------------------

class TestToUsd:
    def test_usd_passthrough(self):
        assert to_usd(100.0, "USD") == 100.0

    def test_gbp(self):
        assert to_usd(100.0, "GBP") == 127.0

    def test_eur(self):
        assert to_usd(100.0, "EUR") == 109.0

    def test_jpy(self):
        assert to_usd(1000.0, "JPY") == 6.7

    def test_cad(self):
        assert to_usd(100.0, "CAD") == 74.0

    def test_unknown_defaults_to_1(self):
        assert to_usd(50.0, "XYZ") == 50.0


# ---------------------------------------------------------------------------
# parse_price_text — basic cases
# ---------------------------------------------------------------------------

class TestParsePriceBasic:
    def test_simple_usd(self):
        p = parse_price_text("$29.99")
        assert p.item_price == 29.99
        assert p.currency == "USD"
        assert p.total_price == 29.99
        assert p.unparseable is False

    def test_gbp(self):
        p = parse_price_text("£15.00")
        assert p.item_price == 15.0
        assert p.currency == "GBP"

    def test_eur(self):
        p = parse_price_text("€50.00")
        assert p.item_price == 50.0
        assert p.currency == "EUR"

    def test_jpy(self):
        p = parse_price_text("¥3000")
        assert p.item_price == 3000.0
        assert p.currency == "JPY"

    def test_cad(self):
        p = parse_price_text("C$45.00")
        assert p.item_price == 45.0
        assert p.currency == "CAD"

    def test_aud(self):
        p = parse_price_text("AU$35.00")
        assert p.item_price == 35.0
        assert p.currency == "AUD"

    def test_commas_in_price(self):
        p = parse_price_text("$1,234.56")
        assert p.item_price == 1234.56
        assert p.total_price == 1234.56

    def test_large_comma_price(self):
        p = parse_price_text("$12,345.67")
        assert p.item_price == 12345.67


# ---------------------------------------------------------------------------
# parse_price_text — shipping
# ---------------------------------------------------------------------------

class TestParsePriceShipping:
    def test_item_plus_shipping(self):
        p = parse_price_text("$29.99 + $4.99 shipping")
        assert p.item_price == 29.99
        assert p.shipping_price == 4.99
        assert p.total_price == 34.98

    def test_free_shipping(self):
        p = parse_price_text("$100.00 + Free Shipping")
        assert p.item_price == 100.0
        assert p.shipping_price == 0.0
        assert p.total_price == 100.0

    def test_free_ship_only(self):
        p = parse_price_text("Free Shipping")
        assert p.shipping_price == 0.0
        assert p.item_price is None
        assert p.unparseable is True

    def test_shipping_postage_variant(self):
        p = parse_price_text("$20.00 + $3.50 postage")
        assert p.item_price == 20.0
        assert p.shipping_price == 3.50
        assert p.total_price == 23.50

    def test_free_delivery(self):
        p = parse_price_text("$50.00 Free delivery")
        assert p.shipping_price == 0.0
        assert p.total_price == 50.0


# ---------------------------------------------------------------------------
# parse_price_text — bare numbers
# ---------------------------------------------------------------------------

class TestParsePriceBareNumber:
    def test_bare_decimal(self):
        p = parse_price_text("29.99")
        assert p.item_price == 29.99
        assert p.currency == "USD"

    def test_bare_with_text(self):
        p = parse_price_text("Price: 45.00")
        assert p.item_price == 45.0


# ---------------------------------------------------------------------------
# parse_price_text — edge cases
# ---------------------------------------------------------------------------

class TestParsePriceEdge:
    def test_empty_string(self):
        p = parse_price_text("")
        assert p.unparseable is True
        assert p.item_price is None

    def test_none_text(self):
        p = parse_price_text("")
        assert p.unparseable is True

    def test_whitespace_only(self):
        p = parse_price_text("   ")
        assert p.unparseable is True

    def test_no_price_text(self):
        p = parse_price_text("Sold listing - no price available")
        assert p.unparseable is True
        assert p.item_price is None

    def test_preserves_raw(self):
        p = parse_price_text("$29.99")
        assert p.raw == "$29.99"

    def test_total_rounds(self):
        p = parse_price_text("$10.11 + $5.22 shipping")
        assert p.total_price == 15.33


# ---------------------------------------------------------------------------
# normalize_comp_price (single CompsRecord)
# ---------------------------------------------------------------------------

def _make_comp(**kwargs) -> CompsRecord:
    defaults = dict(
        source="ebay",
        listing_id="123",
        url="https://example.com/123",
        scraped_at="2025-01-01T00:00:00Z",
    )
    defaults.update(kwargs)
    return CompsRecord(**defaults)


class TestNormalizeCompPrice:
    def test_from_evidence_text(self):
        comp = _make_comp(sold_price_evidence_text="$29.99 + $4.99 shipping")
        normalize_comp_price(comp)
        assert comp.item_price == 29.99
        assert comp.shipping_price == 4.99
        assert comp.total_price == 34.98
        assert comp.total_price_usd == 34.98

    def test_preserves_existing_item_price(self):
        comp = _make_comp(
            item_price=25.0,
            sold_price_evidence_text="$29.99",
        )
        normalize_comp_price(comp)
        assert comp.item_price == 25.0
        assert comp.total_price == 25.0

    def test_fills_total_from_existing_item(self):
        comp = _make_comp(item_price=50.0, shipping_price=5.0)
        normalize_comp_price(comp)
        assert comp.total_price == 55.0
        assert comp.total_price_usd == 55.0

    def test_usd_conversion_gbp(self):
        comp = _make_comp(
            sold_price_evidence_text="£100.00",
            currency="GBP",
        )
        normalize_comp_price(comp)
        assert comp.item_price == 100.0
        assert comp.total_price == 100.0
        assert comp.total_price_usd == 127.0

    def test_no_evidence_no_prices(self):
        comp = _make_comp()
        normalize_comp_price(comp)
        assert comp.total_price is None
        assert comp.total_price_usd is None

    def test_preserves_existing_total(self):
        comp = _make_comp(item_price=10.0, total_price=15.0)
        normalize_comp_price(comp)
        assert comp.total_price == 15.0
        assert comp.total_price_usd == 15.0


# ---------------------------------------------------------------------------
# normalize_comps_prices (batch)
# ---------------------------------------------------------------------------

class TestNormalizeCompsPrices:
    def test_batch(self):
        comps = [
            _make_comp(sold_price_evidence_text="$10.00"),
            _make_comp(sold_price_evidence_text="$20.00 + $3.00 shipping"),
            _make_comp(item_price=30.0),
        ]
        result = normalize_comps_prices(comps)
        assert result is comps
        assert comps[0].total_price == 10.0
        assert comps[1].total_price == 23.0
        assert comps[2].total_price == 30.0

    def test_empty_list(self):
        assert normalize_comps_prices([]) == []

    def test_all_usd_conversion(self):
        comps = [
            _make_comp(sold_price_evidence_text="$50.00"),
            _make_comp(sold_price_evidence_text="C$50.00"),
        ]
        normalize_comps_prices(comps)
        assert comps[0].total_price_usd == 50.0
        assert comps[1].total_price_usd == 37.0  # 50 * 0.74
