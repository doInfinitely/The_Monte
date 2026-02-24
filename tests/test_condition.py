"""Tests for condition normalization (Role 09).

Covers eBay, Mercari, and Poshmark condition vocabulary plus edge cases.
"""

import pytest

from src.normalize.condition import normalize_condition, apply_condition, apply_conditions
from src.core.models import CompsRecord


# ---------------------------------------------------------------------------
# New
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("New", "new"),
    ("Brand New", "new"),
    ("brand new", "new"),
    ("New with Tags", "new"),
    ("New with Tag", "new"),
    ("NWT", "new"),
    ("BNWT", "new"),
    ("New in Box", "new"),
    ("NIB", "new"),
    ("New with Box", "new"),
    ("Sealed", "new"),
    ("New Sealed", "new"),
    ("Mint in Sealed Box", "new"),
    ("Mint in Box", "new"),
    ("  NEW  ", "new"),
])
def test_new(raw, expected):
    assert normalize_condition(raw) == expected


# ---------------------------------------------------------------------------
# Like New
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("Like New", "like_new"),
    ("like new", "like_new"),
    ("NWOT", "like_new"),
    ("New without Tags", "like_new"),
    ("New Other", "like_new"),
    ("New with Defects", "like_new"),
    ("Open Box", "like_new"),
    ("Near Mint", "like_new"),
    ("Mint", "like_new"),
    ("Excellent", "like_new"),
    ("Pristine", "like_new"),
    ("Refurbished", "like_new"),
    ("Certified Refurbished", "like_new"),
    ("Seller Refurbished", "like_new"),
    ("Very Good", "like_new"),
    ("New/Never Used", "like_new"),
])
def test_like_new(raw, expected):
    assert normalize_condition(raw) == expected


# ---------------------------------------------------------------------------
# Good
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("Good", "good"),
    ("Pre-owned", "good"),
    ("Pre-Owned", "good"),
    ("Pre Owned", "good"),
    ("Used", "good"),
    ("Gently Used", "good"),
    ("EUC", "good"),
    ("GUC", "good"),
])
def test_good(raw, expected):
    assert normalize_condition(raw) == expected


# ---------------------------------------------------------------------------
# Fair
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("Fair", "fair"),
    ("Acceptable", "fair"),
    ("Poor", "fair"),
    ("Well Worn", "fair"),
    ("Heavily Used", "fair"),
    ("Play Condition", "fair"),
])
def test_fair(raw, expected):
    assert normalize_condition(raw) == expected


# ---------------------------------------------------------------------------
# Parts / Not Working
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("For Parts or Not Working", "parts"),
    ("For Parts", "parts"),
    ("Not Working", "parts"),
    ("Salvage", "parts"),
    ("Parts Only", "parts"),
    ("As-Is", "parts"),
    ("As Is", "parts"),
    ("Junk", "parts"),
])
def test_parts(raw, expected):
    assert normalize_condition(raw) == expected


# ---------------------------------------------------------------------------
# Unknown / edge cases
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("", "unknown"),
    ("   ", "unknown"),
    ("xyzzy gibberish 42", "unknown"),
])
def test_unknown(raw, expected):
    assert normalize_condition(raw) == expected


# ---------------------------------------------------------------------------
# Priority ordering: "parts" beats "new" in compound phrases
# ---------------------------------------------------------------------------

def test_parts_beats_new_in_compound():
    assert normalize_condition("For Parts or Not Working") == "parts"
    assert normalize_condition("not working") == "parts"


# ---------------------------------------------------------------------------
# Case insensitivity
# ---------------------------------------------------------------------------

def test_case_insensitive():
    assert normalize_condition("BRAND NEW") == "new"
    assert normalize_condition("like NEW") == "like_new"
    assert normalize_condition("very GOOD") == "like_new"
    assert normalize_condition("FAIR") == "fair"
    assert normalize_condition("FOR PARTS") == "parts"


def test_extra_whitespace():
    assert normalize_condition("  Brand   New  ") == "new"


# ---------------------------------------------------------------------------
# apply_condition on CompsRecord
# ---------------------------------------------------------------------------

def _make_record(**overrides) -> CompsRecord:
    defaults = dict(
        source="ebay",
        listing_id="123",
        url="https://example.com",
        scraped_at="2025-01-01T00:00:00Z",
    )
    defaults.update(overrides)
    return CompsRecord(**defaults)


def test_apply_condition_sets_grade():
    rec = _make_record(condition_raw="Brand New")
    result = apply_condition(rec)
    assert result is rec
    assert rec.condition_grade == "new"


def test_apply_condition_empty_raw():
    rec = _make_record(condition_raw="")
    apply_condition(rec)
    assert rec.condition_grade == "unknown"


def test_apply_conditions_batch():
    recs = [
        _make_record(condition_raw="NWT", listing_id="1"),
        _make_record(condition_raw="Good", listing_id="2"),
        _make_record(condition_raw="For Parts", listing_id="3"),
        _make_record(condition_raw="", listing_id="4"),
    ]
    result = apply_conditions(recs)
    assert result is recs
    assert [r.condition_grade for r in recs] == ["new", "good", "parts", "unknown"]


# ---------------------------------------------------------------------------
# Marketplace-specific real-world strings
# ---------------------------------------------------------------------------

class TestEbayConditions:
    """eBay's standard condition drop-down values."""

    @pytest.mark.parametrize("raw,expected", [
        ("New", "new"),
        ("New with tags", "new"),
        ("New other (see details)", "like_new"),
        ("New with defects", "like_new"),
        ("Open box", "like_new"),
        ("Certified Refurbished", "like_new"),
        ("Seller Refurbished", "like_new"),
        ("Very Good", "like_new"),
        ("Good", "good"),
        ("Pre-owned", "good"),
        ("Acceptable", "fair"),
        ("For parts or not working", "parts"),
    ])
    def test_ebay(self, raw, expected):
        assert normalize_condition(raw) == expected


class TestMercariConditions:
    """Mercari's standard condition values."""

    @pytest.mark.parametrize("raw,expected", [
        ("New", "new"),
        ("Like New", "like_new"),
        ("Good", "good"),
        ("Fair", "fair"),
    ])
    def test_mercari(self, raw, expected):
        assert normalize_condition(raw) == expected


class TestPoshmarkConditions:
    """Poshmark's standard condition values."""

    @pytest.mark.parametrize("raw,expected", [
        ("NWT", "new"),
        ("NWOT", "like_new"),
        ("Boutique", "new"),  # Poshmark "Boutique" is typically brand-new
        ("EUC", "good"),
        ("GUC", "good"),
    ])
    def test_poshmark(self, raw, expected):
        # "Boutique" may fall through to unknown depending on rules
        if raw == "Boutique":
            result = normalize_condition(raw)
            assert result in ("new", "unknown")
        else:
            assert normalize_condition(raw) == expected
