from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from ..cache.keys import key_query_to_comps
from ..core.models import CompsRecord
from .base import detect_captcha, is_placeholder_image, query_first

log = logging.getLogger(__name__)

_SOURCE = "poshmark"

# ---------------------------------------------------------------------------
# Selector chains — ordered by preference (most specific first).
# ---------------------------------------------------------------------------

_SEL_CARDS = (
    "[data-et-name='listing']",
    ".card--small",
    ".tile",
    "div[class*='listing']",
)

_SEL_TITLE = (
    ".tile__title",
    "a[title]",
    "span[class*='title']",
    ".listing__title",
)

_SEL_PRICE = (
    ".fw--bold",
    "span[class*='price']",
    "span[class*='Price']",
    "div[class*='price']",
)

_SEL_LINK = (
    "a[href*='/listing/']",
    "a.tile__covershot",
    "a",
)

_SEL_IMAGE = (
    "img.tile__photo",
    "img[data-src*='poshmark']",
    "img[src*='poshmark']",
    "img[src*='cloudfront']",
    "img",
)

_SEL_SOLD = (
    ".sold-tag",
    "[class*='sold']",
    "span.sold-tag",
    "div[class*='Sold']",
)


def _extract_first_price(text: str) -> Optional[float]:
    """Extract the first dollar price from text like '$12.34' or '$1,234.56'."""
    m = re.search(r"\$[\s]*([\d,]+\.?\d*)", text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except (ValueError, IndexError):
        return None


def _listing_id_from_url(url: str) -> str:
    """Extract Poshmark listing ID from URL like /listing/Title-Here-abc123."""
    m = re.search(r"/listing/[^/]+-(\w+)$", url)
    return m.group(1) if m else url


def _to_comps_record(raw: Dict[str, Any], query: str) -> CompsRecord:
    """Convert a raw parsed card dict into a CompsRecord."""
    now = datetime.now(timezone.utc).isoformat()
    price = raw.get("price")
    sold_text = raw.get("sold_text", "")
    url = raw.get("url", "")

    # Determine proof confidence
    if sold_text and price is not None:
        proof = 0.8
    elif price is not None:
        proof = 0.5
    else:
        proof = 0.3

    return CompsRecord(
        source=_SOURCE,
        listing_id=_listing_id_from_url(url),
        url=url,
        status="sold",
        scraped_at=now,
        title=raw.get("title", ""),
        currency="USD",
        item_price=price,
        shipping_price=0.0,
        total_price=price,
        total_price_usd=price,
        image_urls=[raw["image"]] if raw.get("image") else [],
        sold_indicator_text=sold_text,
        sold_price_evidence_text=raw.get("price_text", ""),
        proof_confidence=proof,
        query_context=query,
    )


async def _parse_results(page: Any, limit: int) -> List[Dict[str, Any]]:
    """Parse Poshmark sold listing cards from the current page."""
    cards: List[Any] = []
    for sel in _SEL_CARDS:
        cards = await page.query_selector_all(sel)
        if cards:
            if sel != _SEL_CARDS[0]:
                log.warning("Poshmark card selector %r missed; %r matched", _SEL_CARDS[0], sel)
            break

    results: List[Dict[str, Any]] = []

    for card in cards[:limit + 3]:
        # Title
        title_el = await query_first(card, _SEL_TITLE)
        if title_el is None:
            continue

        title = (await title_el.inner_text()).strip()
        if not title:
            continue

        # Price
        price_el = await query_first(card, _SEL_PRICE)
        price_text = (await price_el.inner_text()).strip() if price_el else ""
        price = _extract_first_price(price_text)

        # Link / URL
        link_el = await query_first(card, _SEL_LINK)
        url = (await link_el.get_attribute("href")) if link_el else ""

        # Image — filter placeholders
        img_el = await query_first(card, _SEL_IMAGE)
        image = (await img_el.get_attribute("src")) if img_el else ""
        if is_placeholder_image(image):
            image = ""

        # Sold indicator
        sold_el = await query_first(card, _SEL_SOLD)
        sold_text = (await sold_el.inner_text()).strip() if sold_el else ""

        results.append({
            "title": title,
            "price": price,
            "price_text": price_text,
            "url": url or "",
            "image": image or "",
            "sold_text": sold_text,
        })

        if len(results) >= limit:
            break

    return results


async def search_sold(
    query: str,
    caps: Dict[str, int],
    cache: Any,
    browser: Any,
) -> List[CompsRecord]:
    """Search Poshmark sold listings for *query*.

    Uses cache if available, falls back gracefully on errors.
    """
    limit = caps.get("max_text_comps_fetched", 40)
    cache_key = key_query_to_comps(_SOURCE, query)

    # Check cache
    if cache is not None:
        try:
            cached = cache.get(cache_key)
            if cached is not None:
                log.debug("Cache hit for Poshmark query: %s", query)
                return [CompsRecord(**r) for r in cached][:limit]
        except Exception:
            log.debug("Cache read error", exc_info=True)

    try:
        url = (
            f"https://poshmark.com/search"
            f"?query={quote_plus(query)}&type=listings&availability=sold_out"
        )
        await browser.get(url)

        # Check for CAPTCHA before parsing
        if await detect_captcha(browser.page):
            log.warning("Poshmark returned CAPTCHA page for query: %s", query)
            return []

        await browser.scroll_to_bottom()

        raw_results = await _parse_results(browser.page, limit)
        records = [_to_comps_record(r, query) for r in raw_results]

        # Cache results
        if cache is not None:
            try:
                cache.set(cache_key, [r.model_dump() for r in records], ttl_seconds=3600)
            except Exception:
                log.debug("Cache write error", exc_info=True)

        return records[:limit]

    except Exception:
        log.exception("Poshmark search_sold failed for query: %s", query)
        return []
