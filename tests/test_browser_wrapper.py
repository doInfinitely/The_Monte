"""Tests for PlaywrightBrowserSession and SeleniumBrowserSession.

All Playwright internals are mocked so no real browser is launched.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.scrapers.browser import PlaywrightBrowserSession, SeleniumBrowserSession


# ---------------------------------------------------------------------------
# helpers: mock Playwright object graph
# ---------------------------------------------------------------------------

def _make_element(text: str = "", attrs: Optional[Dict[str, str]] = None):
    """Build a mock Playwright ElementHandle."""
    el = AsyncMock()
    el.inner_text = AsyncMock(return_value=text)
    el.get_attribute = AsyncMock(side_effect=lambda a: (attrs or {}).get(a))
    return el


def _make_page(
    html: str = "<html></html>",
    elements: Optional[List] = None,
    scroll_heights: Optional[List[int]] = None,
):
    """Build a mock Playwright Page."""
    page = AsyncMock()
    page.goto = AsyncMock()
    page.content = AsyncMock(return_value=html)
    page.set_default_timeout = MagicMock()

    single = elements[0] if elements else None
    page.query_selector = AsyncMock(return_value=single)
    page.query_selector_all = AsyncMock(return_value=elements or [])

    page.wait_for_selector = AsyncMock()
    page.click = AsyncMock()

    heights = list(scroll_heights or [100, 200, 200])
    height_iter = iter(heights)
    page.evaluate = AsyncMock(side_effect=lambda expr: next(height_iter, heights[-1]))

    page.screenshot = AsyncMock(return_value=b"\x89PNG")
    return page


def _make_context(page):
    ctx = AsyncMock()
    ctx.new_page = AsyncMock(return_value=page)
    ctx.cookies = AsyncMock(return_value=[])
    ctx.add_cookies = AsyncMock()
    ctx.close = AsyncMock()
    return ctx


def _make_browser(ctx):
    browser = AsyncMock()
    browser.new_context = AsyncMock(return_value=ctx)
    browser.close = AsyncMock()
    return browser


def _make_playwright(browser):
    pw = AsyncMock()
    pw.chromium = AsyncMock()
    pw.chromium.launch = AsyncMock(return_value=browser)
    pw.stop = AsyncMock()
    return pw


def _patch_playwright(page):
    ctx = _make_context(page)
    browser = _make_browser(ctx)
    pw = _make_playwright(browser)

    cm = AsyncMock()
    cm.start = AsyncMock(return_value=pw)

    return patch("src.scrapers.browser.async_playwright", return_value=cm), ctx


# ---------------------------------------------------------------------------
# PlaywrightBrowserSession
# ---------------------------------------------------------------------------


class TestPlaywrightLifecycle:
    @pytest.mark.asyncio
    async def test_enter_exit(self):
        page = _make_page()
        patcher, ctx = _patch_playwright(page)
        with patcher:
            session = PlaywrightBrowserSession()
            async with session:
                assert session._page is not None
            assert True  # no error on exit

    @pytest.mark.asyncio
    async def test_custom_user_agent(self):
        page = _make_page()
        patcher, ctx = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession(user_agent="TestBot/1.0"):
                pass

    @pytest.mark.asyncio
    async def test_extra_headers(self):
        page = _make_page()
        patcher, ctx = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession(extra_headers={"X-Custom": "yes"}):
                pass

    @pytest.mark.asyncio
    async def test_page_property_before_start_raises(self):
        session = PlaywrightBrowserSession()
        with pytest.raises(AssertionError):
            _ = session.page


class TestPlaywrightGet:
    @pytest.mark.asyncio
    async def test_navigate(self):
        page = _make_page()
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                await s.get("https://example.com")
                page.goto.assert_awaited_once()
                call_args = page.goto.call_args
                assert call_args[0][0] == "https://example.com"


class TestPlaywrightContent:
    @pytest.mark.asyncio
    async def test_returns_html(self):
        page = _make_page(html="<h1>Hi</h1>")
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                html = await s.content()
                assert "<h1>Hi</h1>" in html


class TestPlaywrightQueryText:
    @pytest.mark.asyncio
    async def test_found(self):
        el = _make_element(text="  Hello World  ")
        page = _make_page(elements=[el])
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                txt = await s.query_text("h1")
                assert txt == "Hello World"

    @pytest.mark.asyncio
    async def test_not_found(self):
        page = _make_page(elements=[])
        page.query_selector = AsyncMock(return_value=None)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                assert await s.query_text("h1") is None


class TestPlaywrightQueryAllText:
    @pytest.mark.asyncio
    async def test_multiple(self):
        els = [_make_element("A"), _make_element("B"), _make_element("C")]
        page = _make_page(elements=els)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                result = await s.query_all_text("li")
                assert result == ["A", "B", "C"]

    @pytest.mark.asyncio
    async def test_limit(self):
        els = [_make_element(f"Item{i}") for i in range(10)]
        page = _make_page(elements=els)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                result = await s.query_all_text("li", limit=3)
                assert len(result) == 3

    @pytest.mark.asyncio
    async def test_skips_empty(self):
        els = [_make_element("A"), _make_element(""), _make_element("C")]
        page = _make_page(elements=els)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                result = await s.query_all_text("li")
                assert result == ["A", "C"]


class TestPlaywrightQueryAttr:
    @pytest.mark.asyncio
    async def test_found(self):
        el = _make_element(attrs={"href": "https://link.test"})
        page = _make_page(elements=[el])
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                assert await s.query_attr("a", "href") == "https://link.test"

    @pytest.mark.asyncio
    async def test_missing_attr(self):
        el = _make_element(attrs={})
        page = _make_page(elements=[el])
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                assert await s.query_attr("a", "data-nope") is None

    @pytest.mark.asyncio
    async def test_no_element(self):
        page = _make_page(elements=[])
        page.query_selector = AsyncMock(return_value=None)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                assert await s.query_attr("a", "href") is None


class TestPlaywrightQueryAllAttrs:
    @pytest.mark.asyncio
    async def test_multiple(self):
        els = [
            _make_element(attrs={"src": "/a.png"}),
            _make_element(attrs={"src": "/b.png"}),
        ]
        page = _make_page(elements=els)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                result = await s.query_all_attrs("img", "src")
                assert result == ["/a.png", "/b.png"]

    @pytest.mark.asyncio
    async def test_skips_none(self):
        els = [
            _make_element(attrs={"src": "/a.png"}),
            _make_element(attrs={}),
        ]
        page = _make_page(elements=els)
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                result = await s.query_all_attrs("img", "src")
                assert result == ["/a.png"]


class TestPlaywrightHelpers:
    @pytest.mark.asyncio
    async def test_wait_for_success(self):
        page = _make_page()
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                assert await s.wait_for(".loaded") is True

    @pytest.mark.asyncio
    async def test_wait_for_timeout(self):
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        page = _make_page()
        page.wait_for_selector = AsyncMock(side_effect=PlaywrightTimeout("timeout"))
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                assert await s.wait_for(".never", timeout_ms=100) is False

    @pytest.mark.asyncio
    async def test_click(self):
        page = _make_page()
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                await s.click("button.submit")
                page.click.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_scroll_to_bottom(self):
        page = _make_page(scroll_heights=[100, 200, 300, 300])
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession(timeout_ms=5000) as s:
                await s.scroll_to_bottom(pause_ms=10, max_scrolls=5)
                assert page.evaluate.await_count >= 2

    @pytest.mark.asyncio
    async def test_screenshot(self):
        page = _make_page()
        patcher, _ = _patch_playwright(page)
        with patcher:
            async with PlaywrightBrowserSession() as s:
                data = await s.screenshot("/tmp/test.png")
                assert data == b"\x89PNG"

    @pytest.mark.asyncio
    async def test_cookies_round_trip(self):
        page = _make_page()
        patcher, ctx = _patch_playwright(page)
        ctx.cookies = AsyncMock(return_value=[{"name": "a", "value": "1"}])
        with patcher:
            async with PlaywrightBrowserSession() as s:
                await s.set_cookies([{"name": "a", "value": "1", "url": "https://x.com"}])
                cookies = await s.cookies()
                assert cookies == [{"name": "a", "value": "1"}]


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------


class TestProtocolConformance:
    """Verify both implementations satisfy the BrowserSession protocol shape."""

    def test_playwright_has_protocol_methods(self):
        methods = {"get", "content", "query_text", "query_attr", "query_all_attrs"}
        for m in methods:
            assert hasattr(PlaywrightBrowserSession, m), f"Missing {m}"

    def test_selenium_has_protocol_methods(self):
        methods = {"get", "content", "query_text", "query_attr", "query_all_attrs"}
        for m in methods:
            assert hasattr(SeleniumBrowserSession, m), f"Missing {m}"

    def test_both_have_query_all_text(self):
        assert hasattr(PlaywrightBrowserSession, "query_all_text")
        assert hasattr(SeleniumBrowserSession, "query_all_text")


# ---------------------------------------------------------------------------
# SeleniumBrowserSession (import-gated)
# ---------------------------------------------------------------------------


class TestSeleniumImportError:
    @pytest.mark.asyncio
    async def test_raises_without_selenium(self):
        with patch.dict("sys.modules", {"selenium": None, "selenium.webdriver": None}):
            s = SeleniumBrowserSession()
            with pytest.raises(ImportError, match="selenium is not installed"):
                async with s:
                    pass


class TestSeleniumStubMocked:
    """Test Selenium wrapper with a fully mocked webdriver."""

    @pytest.fixture
    def mock_driver(self):
        driver = MagicMock()
        driver.page_source = "<html><body>selenium</body></html>"
        driver.quit = MagicMock()
        return driver

    @pytest.fixture
    def mock_selenium_module(self, mock_driver):
        """Patch selenium imports to return our mock driver."""
        options_cls = MagicMock()
        options_instance = MagicMock()
        options_cls.return_value = options_instance

        webdriver_mod = MagicMock()
        webdriver_mod.Chrome = MagicMock(return_value=mock_driver)
        webdriver_mod.chrome.options.Options = options_cls

        return {
            "selenium": MagicMock(),
            "selenium.webdriver": webdriver_mod,
            "selenium.webdriver.chrome": MagicMock(),
            "selenium.webdriver.chrome.options": MagicMock(Options=options_cls),
            "selenium.webdriver.common": MagicMock(),
            "selenium.webdriver.common.by": MagicMock(By=MagicMock(CSS_SELECTOR="css selector")),
            "selenium.common": MagicMock(),
            "selenium.common.exceptions": MagicMock(
                NoSuchElementException=type("NoSuchElementException", (Exception,), {})
            ),
        }

    @pytest.mark.asyncio
    async def test_get(self, mock_driver, mock_selenium_module):
        with patch.dict("sys.modules", mock_selenium_module):
            with patch("src.scrapers.browser.asyncio.to_thread", new_callable=lambda: _sync_to_thread):
                s = SeleniumBrowserSession()
                s._driver = mock_driver
                await s.get("https://example.com")
                mock_driver.get.assert_called_once_with("https://example.com")

    @pytest.mark.asyncio
    async def test_content(self, mock_driver, mock_selenium_module):
        with patch.dict("sys.modules", mock_selenium_module):
            with patch("src.scrapers.browser.asyncio.to_thread", new_callable=lambda: _sync_to_thread):
                s = SeleniumBrowserSession()
                s._driver = mock_driver
                html = await s.content()
                assert "selenium" in html

    @pytest.mark.asyncio
    async def test_query_text(self, mock_driver, mock_selenium_module):
        from selenium.webdriver.common.by import By

        el = MagicMock()
        el.text = "  Found It  "
        mock_driver.find_element = MagicMock(return_value=el)

        with patch.dict("sys.modules", mock_selenium_module):
            with patch("src.scrapers.browser.asyncio.to_thread", new_callable=lambda: _sync_to_thread):
                s = SeleniumBrowserSession()
                s._driver = mock_driver
                assert await s.query_text("h1") == "Found It"

    @pytest.mark.asyncio
    async def test_query_all_attrs(self, mock_driver, mock_selenium_module):
        el1 = MagicMock()
        el1.get_attribute = MagicMock(return_value="/img1.png")
        el2 = MagicMock()
        el2.get_attribute = MagicMock(return_value="/img2.png")
        mock_driver.find_elements = MagicMock(return_value=[el1, el2])

        with patch.dict("sys.modules", mock_selenium_module):
            with patch("src.scrapers.browser.asyncio.to_thread", new_callable=lambda: _sync_to_thread):
                s = SeleniumBrowserSession()
                s._driver = mock_driver
                result = await s.query_all_attrs("img", "src")
                assert result == ["/img1.png", "/img2.png"]


def _sync_to_thread():
    """Replace ``asyncio.to_thread`` with direct sync execution for testing."""

    async def _fake_to_thread(fn, *args):
        return fn(*args)

    return _fake_to_thread
