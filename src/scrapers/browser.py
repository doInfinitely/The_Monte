from __future__ import annotations

from typing import List, Optional
from playwright.async_api import async_playwright


class PlaywrightBrowserSession:
    def __init__(self, headless: bool = True):
        self.headless = headless
        self._pw = None
        self._browser = None
        self._page = None

    async def __aenter__(self):
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self.headless)
        ctx = await self._browser.new_context()
        self._page = await ctx.new_page()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self._browser:
                await self._browser.close()
        finally:
            if self._pw:
                await self._pw.stop()

    async def get(self, url: str) -> None:
        assert self._page is not None
        await self._page.goto(url, wait_until="domcontentloaded", timeout=30000)

    async def content(self) -> str:
        assert self._page is not None
        return await self._page.content()

    async def query_text(self, css: str) -> Optional[str]:
        assert self._page is not None
        el = await self._page.query_selector(css)
        if not el:
            return None
        return (await el.inner_text()).strip()

    async def query_attr(self, css: str, attr: str) -> Optional[str]:
        assert self._page is not None
        el = await self._page.query_selector(css)
        if not el:
            return None
        return await el.get_attribute(attr)

    async def query_all_attrs(self, css: str, attr: str, limit: int = 50) -> List[str]:
        assert self._page is not None
        els = await self._page.query_selector_all(css)
        out: List[str] = []
        for el in els[:limit]:
            v = await el.get_attribute(attr)
            if v:
                out.append(v)
        return out
