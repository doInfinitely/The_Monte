"""Tests for src/scrapers/ebay — real Playwright scraping with mock browser."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.scrapers.ebay import (
    search_sold,
    _extract_first_price,
    _listing_id_from_url,
    _to_comps_record,
    _parse_results,
)


# -- helper tests -------------------------------------------------------------

def test_extract_first_price_normal():
    assert _extract_first_price("$85.00") == 85.0


def test_extract_first_price_comma():
    assert _extract_first_price("$1,234.56") == 1234.56


def test_extract_first_price_no_match():
    assert _extract_first_price("no price here") is None


def test_extract_first_price_multiple():
    assert _extract_first_price("$10.00 to $20.00") == 10.0


def test_listing_id_from_url():
    assert _listing_id_from_url("https://www.ebay.com/itm/123456789") == "123456789"


def test_listing_id_from_url_no_match():
    assert _listing_id_from_url("https://example.com") == "https://example.com"


# -- _to_comps_record ---------------------------------------------------------

def test_to_comps_record_with_sold():
    raw = {
        "title": "Nike Shoes",
        "price": 85.0,
        "price_text": "$85.00",
        "url": "https://www.ebay.com/itm/123",
        "image": "https://img.com/shoe.jpg",
        "sold_text": "Sold Jun 15, 2025",
    }
    rec = _to_comps_record(raw, "nike shoes")
    assert rec.source == "ebay"
    assert rec.listing_id == "123"
    assert rec.title == "Nike Shoes"
    assert rec.total_price == 85.0
    assert rec.proof_confidence == 0.85
    assert rec.query_context == "nike shoes"
    assert len(rec.image_urls) == 1


def test_to_comps_record_no_sold_text():
    raw = {
        "title": "Item",
        "price": 10.0,
        "price_text": "$10.00",
        "url": "",
        "image": "",
        "sold_text": "",
    }
    rec = _to_comps_record(raw, "query")
    assert rec.proof_confidence == 0.6


def test_to_comps_record_no_price():
    raw = {
        "title": "Item",
        "price": None,
        "price_text": "",
        "url": "",
        "image": "",
        "sold_text": "",
    }
    rec = _to_comps_record(raw, "query")
    assert rec.proof_confidence == 0.4


# -- mock element helpers ------------------------------------------------------

def _make_mock_element(text="", attrs=None, children=None):
    """Create a mock element with inner_text and get_attribute."""
    el = AsyncMock()
    el.inner_text = AsyncMock(return_value=text)
    el.get_attribute = AsyncMock(side_effect=lambda attr: (attrs or {}).get(attr))
    el.query_selector = AsyncMock(side_effect=lambda sel: (children or {}).get(sel))
    el.query_selector_all = AsyncMock(return_value=[])
    return el


def _make_card(title="Test Item", price="$50.00", url="https://ebay.com/itm/999",
               image="https://img.com/pic.jpg", sold_text="Sold", is_promo=False):
    """Build a mock eBay card element."""
    title_text = "Shop on eBay" if is_promo else title

    title_el = _make_mock_element(title_text)
    price_el = _make_mock_element(price)
    link_el = _make_mock_element(attrs={"href": url})
    img_el = _make_mock_element(attrs={"src": image})
    sold_el = _make_mock_element(sold_text) if sold_text else None

    children = {
        # Primary selectors
        ".s-item__title span[role='heading']": title_el,
        ".s-item__price": price_el,
        "a.s-item__link": link_el,
        ".s-item__image-wrapper img": img_el,
        ".POSITIVE": sold_el,
        # Fallback selectors
        ".s-item__title": title_el,
        "h3.s-item__title": title_el,
        "span.s-item__price": price_el,
        "span[class*='price']": price_el,
        "a[href*='/itm/']": link_el,
        ".s-item__image img": img_el,
        "img[src*='ebayimg']": img_el,
        "span.POSITIVE": sold_el,
        ".s-item__caption span": sold_el,
    }
    card = _make_mock_element(children=children)
    return card


@pytest.mark.asyncio
async def test_parse_results_normal():
    cards = [_make_card(title="Item 1", price="$10.00"), _make_card(title="Item 2", price="$20.00")]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=10)
    assert len(results) == 2
    assert results[0]["title"] == "Item 1"
    assert results[1]["title"] == "Item 2"


@pytest.mark.asyncio
async def test_parse_results_skips_promo():
    cards = [_make_card(is_promo=True), _make_card(title="Real Item")]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=10)
    assert len(results) == 1
    assert results[0]["title"] == "Real Item"


@pytest.mark.asyncio
async def test_parse_results_respects_limit():
    cards = [_make_card(title=f"Item {i}") for i in range(10)]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=3)
    assert len(results) == 3


@pytest.mark.asyncio
async def test_parse_results_filters_placeholder_images():
    """Cards with placeholder image URLs should get image set to empty."""
    cards = [_make_card(title="Item", image="data:image/gif;base64,placeholder")]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=10)
    assert len(results) == 1
    assert results[0]["image"] == ""


# -- search_sold integration --------------------------------------------------

@pytest.mark.asyncio
async def test_search_sold_source():
    """Results always have source='ebay'."""
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.query_selector_all = AsyncMock(return_value=[
        _make_card(title="Test", price="$25.00"),
    ])
    # CAPTCHA detection returns False (no CAPTCHA)
    browser.page.title = AsyncMock(return_value="eBay Search")
    browser.page.evaluate = AsyncMock(return_value="Some results here")

    comps = await search_sold("test query", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert len(comps) >= 1
    for c in comps:
        assert c.source == "ebay"


@pytest.mark.asyncio
async def test_search_sold_cap_respected():
    """Results capped by max_text_comps_fetched."""
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.query_selector_all = AsyncMock(return_value=[
        _make_card(title=f"Item {i}", price=f"${10+i}.00") for i in range(20)
    ])
    browser.page.title = AsyncMock(return_value="eBay")
    browser.page.evaluate = AsyncMock(return_value="results")

    comps = await search_sold("test", {"max_text_comps_fetched": 5}, cache=None, browser=browser)
    assert len(comps) <= 5


@pytest.mark.asyncio
async def test_search_sold_cache_hit():
    """Cache hit returns cached results without calling browser."""
    from src.core.models import CompsRecord
    from datetime import datetime, timezone

    cached_data = [CompsRecord(
        source="ebay", listing_id="cached1", url="https://ebay.com/itm/cached1",
        status="sold", scraped_at=datetime.now(timezone.utc).isoformat(),
        title="Cached Item", total_price=99.0, total_price_usd=99.0,
        proof_confidence=0.85,
    ).model_dump()]

    cache = MagicMock()
    cache.get.return_value = cached_data

    browser = AsyncMock()
    comps = await search_sold("cached query", {"max_text_comps_fetched": 10}, cache=cache, browser=browser)

    assert len(comps) == 1
    assert comps[0].title == "Cached Item"
    browser.get.assert_not_called()


@pytest.mark.asyncio
async def test_search_sold_cache_miss():
    """Cache miss triggers browser scraping."""
    cache = MagicMock()
    cache.get.return_value = None

    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.query_selector_all = AsyncMock(return_value=[
        _make_card(title="Fresh Item", price="$30.00"),
    ])
    browser.page.title = AsyncMock(return_value="eBay")
    browser.page.evaluate = AsyncMock(return_value="results")

    comps = await search_sold("fresh query", {"max_text_comps_fetched": 10}, cache=cache, browser=browser)
    assert len(comps) >= 1
    cache.set.assert_called_once()


@pytest.mark.asyncio
async def test_search_sold_browser_error():
    """Browser error returns empty list."""
    browser = AsyncMock()
    browser.get.side_effect = RuntimeError("Connection failed")

    comps = await search_sold("error query", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert comps == []


@pytest.mark.asyncio
async def test_search_sold_captcha_returns_empty():
    """CAPTCHA detection causes early return with empty list."""
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.title = AsyncMock(return_value="Security Check")
    browser.page.evaluate = AsyncMock(return_value="Please verify you are human to continue")

    comps = await search_sold("captcha query", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert comps == []
