"""Tests for src/scrapers/base — shared helpers (selector chains, CAPTCHA, placeholders)."""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock

from src.scrapers.base import (
    query_first,
    query_first_all,
    is_placeholder_image,
    detect_captcha,
)


# -- query_first ---------------------------------------------------------------

def _make_el(text="found"):
    el = AsyncMock()
    el.inner_text = AsyncMock(return_value=text)
    return el


@pytest.mark.asyncio
async def test_query_first_primary_hit():
    """Returns the element when the primary selector matches."""
    expected = _make_el("primary")
    parent = AsyncMock()
    parent.query_selector = AsyncMock(return_value=expected)

    result = await query_first(parent, [".primary", ".fallback"])
    assert result is expected


@pytest.mark.asyncio
async def test_query_first_fallback_hit():
    """Falls back to later selectors when primary misses."""
    fallback_el = _make_el("fallback")

    async def _qs(sel):
        if sel == ".primary":
            return None
        return fallback_el

    parent = AsyncMock()
    parent.query_selector = _qs

    result = await query_first(parent, [".primary", ".fallback"])
    assert result is fallback_el


@pytest.mark.asyncio
async def test_query_first_all_miss():
    """Returns None when no selector matches."""
    parent = AsyncMock()
    parent.query_selector = AsyncMock(return_value=None)

    result = await query_first(parent, [".a", ".b", ".c"])
    assert result is None


# -- query_first_all -----------------------------------------------------------

@pytest.mark.asyncio
async def test_query_first_all_primary_hit():
    els = [_make_el(), _make_el()]
    parent = AsyncMock()
    parent.query_selector_all = AsyncMock(return_value=els)

    result = await query_first_all(parent, [".primary", ".fallback"])
    assert result == els


@pytest.mark.asyncio
async def test_query_first_all_fallback():
    fallback_els = [_make_el()]

    async def _qsa(sel):
        if sel == ".primary":
            return []
        return fallback_els

    parent = AsyncMock()
    parent.query_selector_all = _qsa

    result = await query_first_all(parent, [".primary", ".fallback"])
    assert result == fallback_els


@pytest.mark.asyncio
async def test_query_first_all_no_match():
    parent = AsyncMock()
    parent.query_selector_all = AsyncMock(return_value=[])

    result = await query_first_all(parent, [".a", ".b"])
    assert result == []


# -- is_placeholder_image ------------------------------------------------------

def test_placeholder_empty():
    assert is_placeholder_image("") is True


def test_placeholder_data_uri():
    assert is_placeholder_image("data:image/gif;base64,R0lGODlh") is True


def test_placeholder_tracking_pixel():
    assert is_placeholder_image("https://example.com/gif/s.gif") is True


def test_placeholder_word():
    assert is_placeholder_image("https://cdn.example.com/placeholder.png") is True


def test_placeholder_1x1():
    assert is_placeholder_image("https://example.com/1x1.png") is True


def test_not_placeholder_real_image():
    assert is_placeholder_image("https://i.ebayimg.com/images/g/abc123/s-l500.jpg") is False


def test_not_placeholder_mercari():
    assert is_placeholder_image("https://static.mercdn.net/item/detail/orig/photos/m12345_1.jpg") is False


# -- detect_captcha ------------------------------------------------------------

@pytest.mark.asyncio
async def test_detect_captcha_clean_page():
    page = AsyncMock()
    page.title = AsyncMock(return_value="eBay - Electronics, Cars, Fashion")
    page.evaluate = AsyncMock(return_value="Welcome to eBay, shop deals on electronics")

    assert await detect_captcha(page) is False


@pytest.mark.asyncio
async def test_detect_captcha_cloudflare():
    page = AsyncMock()
    page.title = AsyncMock(return_value="Just a moment...")
    page.evaluate = AsyncMock(return_value="Checking if the site connection is secure cf-challenge")

    assert await detect_captcha(page) is True


@pytest.mark.asyncio
async def test_detect_captcha_recaptcha():
    page = AsyncMock()
    page.title = AsyncMock(return_value="Verify")
    page.evaluate = AsyncMock(return_value="Please complete the recaptcha to continue")

    assert await detect_captcha(page) is True


@pytest.mark.asyncio
async def test_detect_captcha_robot_check():
    page = AsyncMock()
    page.title = AsyncMock(return_value="Security Check")
    page.evaluate = AsyncMock(return_value="Are you a robot? Please verify you are human")

    assert await detect_captcha(page) is True


@pytest.mark.asyncio
async def test_detect_captcha_access_denied():
    page = AsyncMock()
    page.title = AsyncMock(return_value="Access Denied")
    page.evaluate = AsyncMock(return_value="You have been blocked due to unusual traffic")

    assert await detect_captcha(page) is True


@pytest.mark.asyncio
async def test_detect_captcha_handles_error():
    """CAPTCHA detection gracefully handles page errors."""
    page = AsyncMock()
    page.title = AsyncMock(side_effect=RuntimeError("page crashed"))

    assert await detect_captcha(page) is False
