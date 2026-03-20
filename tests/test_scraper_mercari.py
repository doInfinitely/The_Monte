"""Tests for src/scrapers/mercari — real Playwright scraping with mock browser."""
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.scrapers.mercari import (
    search_sold,
    _extract_first_price,
    _listing_id_from_url,
    _to_comps_record,
    _parse_results,
)


# -- helper tests -------------------------------------------------------------

def test_extract_first_price_normal():
    assert _extract_first_price("$78.00") == 78.0


def test_extract_first_price_comma():
    assert _extract_first_price("$2,500.00") == 2500.0


def test_extract_first_price_no_match():
    assert _extract_first_price("free") is None


def test_listing_id_from_url():
    assert _listing_id_from_url("https://www.mercari.com/item/m12345678/") == "12345678"


def test_listing_id_from_url_no_match():
    assert _listing_id_from_url("https://example.com") == "https://example.com"


# -- _to_comps_record ---------------------------------------------------------

def test_to_comps_record_with_sold():
    raw = {
        "title": "Nike Shoes",
        "price": 78.0,
        "price_text": "$78.00",
        "url": "https://www.mercari.com/item/m12345678/",
        "image": "https://static.mercdn.net/img.jpg",
        "sold_text": "Sold",
    }
    rec = _to_comps_record(raw, "nike shoes")
    assert rec.source == "mercari"
    assert rec.listing_id == "12345678"
    assert rec.total_price == 78.0
    assert rec.proof_confidence == 0.7
    assert rec.shipping_price == 0.0  # shipping included


def test_to_comps_record_no_sold_text():
    raw = {"title": "Item", "price": 10.0, "price_text": "$10.00",
           "url": "", "image": "", "sold_text": ""}
    rec = _to_comps_record(raw, "query")
    assert rec.proof_confidence == 0.5


def test_to_comps_record_no_price():
    raw = {"title": "Item", "price": None, "price_text": "",
           "url": "", "image": "", "sold_text": ""}
    rec = _to_comps_record(raw, "query")
    assert rec.proof_confidence == 0.3


# -- mock element helpers ------------------------------------------------------

def _make_mock_element(text="", attrs=None, children=None):
    el = AsyncMock()
    el.inner_text = AsyncMock(return_value=text)
    el.get_attribute = AsyncMock(side_effect=lambda attr: (attrs or {}).get(attr))
    el.query_selector = AsyncMock(side_effect=lambda sel: (children or {}).get(sel))
    el.query_selector_all = AsyncMock(return_value=[])
    return el


def _make_card(title="Test Item", price="$50.00",
               url="https://www.mercari.com/item/m99999/",
               image="https://static.mercdn.net/pic.jpg", sold_text="Sold"):
    title_el = _make_mock_element(title)
    price_el = _make_mock_element(price)
    img_el = _make_mock_element(attrs={"src": image})
    sold_el = _make_mock_element(sold_text) if sold_text else None

    children = {
        # Primary selectors
        "[data-testid='ItemName']": title_el,
        "[data-testid='ItemPrice']": price_el,
        "[data-testid='SoldBadge']": sold_el,
        # Fallback selectors
        "[data-testid='ItemInfo'] span": title_el,
        "span[class*='ItemName']": title_el,
        "span": title_el,
        "span[class*='price']": price_el,
        "span[class*='Price']": price_el,
        "span[class*='sold']": None,
        "span[class*='Sold']": None,
        "div[class*='sold']": None,
        # Link + Image
        "a[href*='/item/']": _make_mock_element(attrs={"href": url}),
        "img[src*='mercdn']": img_el,
        "img[src*='static.mercdn']": img_el,
        "img[data-testid]": img_el,
        "img": img_el,
    }
    card = _make_mock_element(children=children)
    card.get_attribute = AsyncMock(return_value=url)
    return card


# -- _parse_results ------------------------------------------------------------

@pytest.mark.asyncio
async def test_parse_results_normal():
    cards = [_make_card(title="Item 1"), _make_card(title="Item 2")]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=10)
    assert len(results) == 2


@pytest.mark.asyncio
async def test_parse_results_respects_limit():
    cards = [_make_card(title=f"Item {i}") for i in range(10)]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=3)
    assert len(results) == 3


@pytest.mark.asyncio
async def test_parse_results_filters_placeholder_images():
    """Placeholder images should be filtered out."""
    cards = [_make_card(title="Item", image="data:image/gif;base64,R0lGODlh")]
    page = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=cards)

    results = await _parse_results(page, limit=10)
    assert len(results) == 1
    assert results[0]["image"] == ""


# -- search_sold ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_sold_source():
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.query_selector_all = AsyncMock(return_value=[
        _make_card(title="Test"),
    ])
    browser.page.title = AsyncMock(return_value="Mercari")
    browser.page.evaluate = AsyncMock(return_value="search results")

    comps = await search_sold("test", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert len(comps) >= 1
    for c in comps:
        assert c.source == "mercari"


@pytest.mark.asyncio
async def test_search_sold_cap_respected():
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.query_selector_all = AsyncMock(return_value=[
        _make_card(title=f"Item {i}") for i in range(20)
    ])
    browser.page.title = AsyncMock(return_value="Mercari")
    browser.page.evaluate = AsyncMock(return_value="results")

    comps = await search_sold("test", {"max_text_comps_fetched": 5}, cache=None, browser=browser)
    assert len(comps) <= 5


@pytest.mark.asyncio
async def test_search_sold_cache_hit():
    from src.core.models import CompsRecord
    from datetime import datetime, timezone

    cached_data = [CompsRecord(
        source="mercari", listing_id="cached1", url="https://mercari.com/item/m1/",
        status="sold", scraped_at=datetime.now(timezone.utc).isoformat(),
        title="Cached", total_price=50.0, total_price_usd=50.0, proof_confidence=0.7,
    ).model_dump()]

    cache = MagicMock()
    cache.get.return_value = cached_data
    browser = AsyncMock()

    comps = await search_sold("cached", {"max_text_comps_fetched": 10}, cache=cache, browser=browser)
    assert len(comps) == 1
    assert comps[0].title == "Cached"
    browser.get.assert_not_called()


@pytest.mark.asyncio
async def test_search_sold_cache_miss():
    cache = MagicMock()
    cache.get.return_value = None

    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.query_selector_all = AsyncMock(return_value=[_make_card()])
    browser.page.title = AsyncMock(return_value="Mercari")
    browser.page.evaluate = AsyncMock(return_value="results")

    comps = await search_sold("fresh", {"max_text_comps_fetched": 10}, cache=cache, browser=browser)
    assert len(comps) >= 1
    cache.set.assert_called_once()


@pytest.mark.asyncio
async def test_search_sold_browser_error():
    browser = AsyncMock()
    browser.get.side_effect = RuntimeError("Timeout")

    comps = await search_sold("error", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert comps == []


@pytest.mark.asyncio
async def test_search_sold_captcha_returns_empty():
    """CAPTCHA detection causes early return with empty list."""
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.title = AsyncMock(return_value="Verify")
    browser.page.evaluate = AsyncMock(return_value="Are you a robot? Please complete the captcha")

    comps = await search_sold("captcha", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert comps == []


@pytest.mark.asyncio
async def test_search_sold_spa_fallback_selectors():
    """When primary SPA wait selector misses, fallbacks are tried."""
    browser = AsyncMock()
    browser.page = AsyncMock()
    browser.page.title = AsyncMock(return_value="Mercari")
    browser.page.evaluate = AsyncMock(return_value="results")
    browser.page.query_selector_all = AsyncMock(return_value=[_make_card()])

    # wait_for returns False for primary, True for fallback
    call_count = 0
    async def _wait_for(sel, *, timeout_ms=None):
        nonlocal call_count
        call_count += 1
        return call_count > 1  # first call fails, second succeeds

    browser.wait_for = _wait_for

    comps = await search_sold("test", {"max_text_comps_fetched": 10}, cache=None, browser=browser)
    assert len(comps) >= 1
