"""Browser session wrappers implementing the ``BrowserSession`` protocol.

Default: Playwright (async, headless Chromium).
Fallback: Selenium stub with the same async-compatible API.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Dict, List, Optional

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
    TimeoutError as PlaywrightTimeout,
)

log = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_MS = 30_000
_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class PlaywrightBrowserSession:
    """Async context-managed Playwright browser session.

    Example usage::

        async with PlaywrightBrowserSession() as browser:
            await browser.get("https://example.com")
            title = await browser.query_text("h1")
    """

    def __init__(
        self,
        headless: bool = True,
        timeout_ms: int = _DEFAULT_TIMEOUT_MS,
        user_agent: Optional[str] = _DEFAULT_USER_AGENT,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.user_agent = user_agent
        self.extra_headers = extra_headers or {}

        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._ctx: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

    # -- lifecycle -----------------------------------------------------------

    async def __aenter__(self) -> "PlaywrightBrowserSession":
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self.headless)
        ctx_kwargs: Dict = {"user_agent": self.user_agent} if self.user_agent else {}
        if self.extra_headers:
            ctx_kwargs["extra_http_headers"] = self.extra_headers
        self._ctx = await self._browser.new_context(**ctx_kwargs)
        self._page = await self._ctx.new_page()
        self._page.set_default_timeout(self.timeout_ms)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:  # type: ignore[override]
        try:
            if self._ctx:
                await self._ctx.close()
        except Exception:
            log.debug("ctx close error (suppressed)", exc_info=True)
        try:
            if self._browser:
                await self._browser.close()
        except Exception:
            log.debug("browser close error (suppressed)", exc_info=True)
        try:
            if self._pw:
                await self._pw.stop()
        except Exception:
            log.debug("pw stop error (suppressed)", exc_info=True)

    @property
    def page(self) -> Page:
        """Direct access to the underlying Playwright ``Page`` for advanced use."""
        assert self._page is not None, "Session not started — use `async with`."
        return self._page

    # -- BrowserSession protocol ---------------------------------------------

    async def get(self, url: str) -> None:
        await self.page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)

    async def content(self) -> str:
        return await self.page.content()

    async def query_text(self, css: str) -> Optional[str]:
        el = await self.page.query_selector(css)
        if el is None:
            return None
        return (await el.inner_text()).strip()

    async def query_all_text(self, css: str, limit: int = 50) -> List[str]:
        """Return inner text of all elements matching *css*, up to *limit*."""
        els = await self.page.query_selector_all(css)
        out: List[str] = []
        for el in els[:limit]:
            txt = (await el.inner_text()).strip()
            if txt:
                out.append(txt)
        return out

    async def query_attr(self, css: str, attr: str) -> Optional[str]:
        el = await self.page.query_selector(css)
        if el is None:
            return None
        return await el.get_attribute(attr)

    async def query_all_attrs(self, css: str, attr: str, limit: int = 50) -> List[str]:
        els = await self.page.query_selector_all(css)
        out: List[str] = []
        for el in els[:limit]:
            v = await el.get_attribute(attr)
            if v:
                out.append(v)
        return out

    def new_tab(self) -> "BrowserTab":
        """Create a new tab (page) that shares this browser context."""
        assert self._ctx is not None, "Session not started — use `async with`."
        return BrowserTab(self._ctx, self.timeout_ms)

    # -- helpers beyond the protocol -----------------------------------------

    async def wait_for(self, css: str, *, timeout_ms: Optional[int] = None) -> bool:
        """Wait for a selector to appear. Returns ``True`` on success, ``False`` on timeout."""
        try:
            await self.page.wait_for_selector(css, timeout=timeout_ms or self.timeout_ms)
            return True
        except PlaywrightTimeout:
            return False

    async def click(self, css: str, *, timeout_ms: Optional[int] = None) -> None:
        await self.page.click(css, timeout=timeout_ms or self.timeout_ms)

    async def scroll_to_bottom(self, pause_ms: int = 500, max_scrolls: int = 10) -> None:
        """Incrementally scroll to load lazy content."""
        for _ in range(max_scrolls):
            prev = await self.page.evaluate("document.body.scrollHeight")
            await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(pause_ms / 1000)
            curr = await self.page.evaluate("document.body.scrollHeight")
            if curr == prev:
                break

    async def screenshot(self, path: str = "screenshot.png") -> bytes:
        return await self.page.screenshot(path=path)

    async def cookies(self) -> List[Dict]:
        assert self._ctx is not None
        return await self._ctx.cookies()

    async def set_cookies(self, cookies: List[Dict]) -> None:
        assert self._ctx is not None
        await self._ctx.add_cookies(cookies)


class BrowserTab:
    """A lightweight tab (new page) within an existing browser context.

    Shares the browser context but has its own isolated page, so multiple
    tabs can navigate concurrently without aborting each other.

    Usage::

        async with PlaywrightBrowserSession() as browser:
            async with browser.new_tab() as tab:
                await tab.get("https://example.com")
    """

    def __init__(self, ctx: BrowserContext, timeout_ms: int) -> None:
        self._ctx = ctx
        self.timeout_ms = timeout_ms
        self._page: Optional[Page] = None

    async def __aenter__(self) -> "BrowserTab":
        self._page = await self._ctx.new_page()
        self._page.set_default_timeout(self.timeout_ms)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._page:
            try:
                await self._page.close()
            except Exception:
                log.debug("tab page close error (suppressed)", exc_info=True)

    @property
    def page(self) -> Page:
        assert self._page is not None, "Tab not started — use `async with`."
        return self._page

    async def get(self, url: str) -> None:
        await self.page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)

    async def content(self) -> str:
        return await self.page.content()

    async def query_text(self, css: str) -> Optional[str]:
        el = await self.page.query_selector(css)
        if el is None:
            return None
        return (await el.inner_text()).strip()

    async def query_all_text(self, css: str, limit: int = 50) -> List[str]:
        els = await self.page.query_selector_all(css)
        out: List[str] = []
        for el in els[:limit]:
            txt = (await el.inner_text()).strip()
            if txt:
                out.append(txt)
        return out

    async def query_attr(self, css: str, attr: str) -> Optional[str]:
        el = await self.page.query_selector(css)
        if el is None:
            return None
        return await el.get_attribute(attr)

    async def query_all_attrs(self, css: str, attr: str, limit: int = 50) -> List[str]:
        els = await self.page.query_selector_all(css)
        out: List[str] = []
        for el in els[:limit]:
            v = await el.get_attribute(attr)
            if v:
                out.append(v)
        return out

    async def wait_for(self, css: str, *, timeout_ms: Optional[int] = None) -> bool:
        try:
            await self.page.wait_for_selector(css, timeout=timeout_ms or self.timeout_ms)
            return True
        except PlaywrightTimeout:
            return False

    async def click(self, css: str, *, timeout_ms: Optional[int] = None) -> None:
        await self.page.click(css, timeout=timeout_ms or self.timeout_ms)

    async def scroll_to_bottom(self, pause_ms: int = 500, max_scrolls: int = 10) -> None:
        for _ in range(max_scrolls):
            prev = await self.page.evaluate("document.body.scrollHeight")
            await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(pause_ms / 1000)
            curr = await self.page.evaluate("document.body.scrollHeight")
            if curr == prev:
                break


# ---------------------------------------------------------------------------
# Selenium fallback stub
# ---------------------------------------------------------------------------

class SeleniumBrowserSession:
    """Optional Selenium-based fallback with the same async-style API.

    Wraps synchronous Selenium calls in ``asyncio.to_thread`` so callers
    can ``await`` them identically to ``PlaywrightBrowserSession``.

    Requires ``selenium`` and a compatible webdriver (e.g. ``chromedriver``)
    to be installed separately — neither is declared as a project dependency.

    Example usage::

        async with SeleniumBrowserSession() as browser:
            await browser.get("https://example.com")
            title = await browser.query_text("h1")
    """

    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self._driver = None

    async def __aenter__(self) -> "SeleniumBrowserSession":
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
        except ImportError as exc:
            raise ImportError(
                "selenium is not installed. "
                "Install it with: pip install selenium"
            ) from exc

        opts = Options()
        if self.headless:
            opts.add_argument("--headless=new")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        self._driver = await asyncio.to_thread(webdriver.Chrome, options=opts)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:  # type: ignore[override]
        if self._driver:
            await asyncio.to_thread(self._driver.quit)

    def _require_driver(self):
        assert self._driver is not None, "Session not started — use `async with`."
        return self._driver

    async def get(self, url: str) -> None:
        await asyncio.to_thread(self._require_driver().get, url)

    async def content(self) -> str:
        return await asyncio.to_thread(
            lambda: self._require_driver().page_source
        )

    async def query_text(self, css: str) -> Optional[str]:
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import NoSuchElementException

        def _do():
            try:
                el = self._require_driver().find_element(By.CSS_SELECTOR, css)
                return el.text.strip()
            except NoSuchElementException:
                return None

        return await asyncio.to_thread(_do)

    async def query_all_text(self, css: str, limit: int = 50) -> List[str]:
        from selenium.webdriver.common.by import By

        def _do():
            els = self._require_driver().find_elements(By.CSS_SELECTOR, css)
            return [el.text.strip() for el in els[:limit] if el.text.strip()]

        return await asyncio.to_thread(_do)

    async def query_attr(self, css: str, attr: str) -> Optional[str]:
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import NoSuchElementException

        def _do():
            try:
                el = self._require_driver().find_element(By.CSS_SELECTOR, css)
                return el.get_attribute(attr)
            except NoSuchElementException:
                return None

        return await asyncio.to_thread(_do)

    async def query_all_attrs(self, css: str, attr: str, limit: int = 50) -> List[str]:
        from selenium.webdriver.common.by import By

        def _do():
            els = self._require_driver().find_elements(By.CSS_SELECTOR, css)
            out: List[str] = []
            for el in els[:limit]:
                v = el.get_attribute(attr)
                if v:
                    out.append(v)
            return out

        return await asyncio.to_thread(_do)
