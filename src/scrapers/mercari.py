from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from ..cache.keys import key_query_to_comps
from ..core.models import CompsRecord

log = logging.getLogger(__name__)

_SOURCE = "mercari"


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
    """Extract Mercari listing ID from URL like /item/m12345."""
    m = re.search(r"/item/m(\d+)", url)
    return m.group(1) if m else url


def _to_comps_record(raw: Dict[str, Any], query: str) -> CompsRecord:
    """Convert a raw parsed card dict into a CompsRecord."""
    now = datetime.now(timezone.utc).isoformat()
    price = raw.get("price")
    sold_text = raw.get("sold_text", "")
    url = raw.get("url", "")

    # Determine proof confidence — shipping included in price
    if sold_text and price is not None:
        proof = 0.7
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
        shipping_price=0.0,  # shipping included in Mercari price
        total_price=price,
        total_price_usd=price,
        image_urls=[raw["image"]] if raw.get("image") else [],
        sold_indicator_text=sold_text,
        sold_price_evidence_text=raw.get("price_text", ""),
        proof_confidence=proof,
        query_context=query,
    )


async def _parse_results(page: Any, limit: int) -> List[Dict[str, Any]]:
    """Parse Mercari sold listing cards from the current page."""
    # Try data-testid first, then fallback
    cards = await page.query_selector_all("[data-testid='ItemCell']")
    if not cards:
        cards = await page.query_selector_all("a[href*='/item/']")

    results: List[Dict[str, Any]] = []

    for card in cards[:limit + 3]:
        # Title
        title_el = await card.query_selector("[data-testid='ItemName']")
        if title_el is None:
            title_el = await card.query_selector("span")
        if title_el is None:
            continue

        title = (await title_el.inner_text()).strip()
        if not title:
            continue

        # Price
        price_el = await card.query_selector("[data-testid='ItemPrice']")
        if price_el is None:
            price_el = await card.query_selector("span[class*='price']")
        price_text = (await price_el.inner_text()).strip() if price_el else ""
        price = _extract_first_price(price_text)

        # Link / URL
        url = (await card.get_attribute("href")) or ""
        if not url:
            link_el = await card.query_selector("a[href*='/item/']")
            url = (await link_el.get_attribute("href")) if link_el else ""

        # Image
        img_el = await card.query_selector("img")
        image = (await img_el.get_attribute("src")) if img_el else ""

        # Sold indicator
        sold_el = await card.query_selector("[data-testid='SoldBadge']")
        if sold_el is None:
            sold_el = await card.query_selector("span[class*='sold']")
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
    """Search Mercari sold listings for *query*.

    Uses cache if available, falls back gracefully on errors.
    """
    limit = caps.get("max_text_comps_fetched", 40)
    cache_key = key_query_to_comps(_SOURCE, query)

    # Check cache
    if cache is not None:
        try:
            cached = cache.get(cache_key)
            if cached is not None:
                log.debug("Cache hit for Mercari query: %s", query)
                return [CompsRecord(**r) for r in cached][:limit]
        except Exception:
            log.debug("Cache read error", exc_info=True)

    try:
        url = (
            f"https://www.mercari.com/search/"
            f"?keyword={quote_plus(query)}&status=sold_out&sortBy=SORT_BY_CREATED_TIME"
        )
        await browser.get(url)

        # React SPA — wait for card selector before parsing
        card_sel = "[data-testid='ItemCell']"
        await browser.wait_for(card_sel)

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
        log.exception("Mercari search_sold failed for query: %s", query)
        return []
