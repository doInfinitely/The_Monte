from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from ..cache.keys import key_query_to_comps
from ..core.models import CompsRecord

log = logging.getLogger(__name__)

_SOURCE = "ebay"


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
    """Extract eBay listing ID from URL like /itm/123456."""
    m = re.search(r"/itm/(\d+)", url)
    return m.group(1) if m else url


def _to_comps_record(raw: Dict[str, Any], query: str) -> CompsRecord:
    """Convert a raw parsed card dict into a CompsRecord."""
    now = datetime.now(timezone.utc).isoformat()
    price = raw.get("price")
    sold_text = raw.get("sold_text", "")
    url = raw.get("url", "")

    # Determine proof confidence
    if sold_text and price is not None:
        proof = 0.85
    elif price is not None:
        proof = 0.6
    else:
        proof = 0.4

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
    """Parse eBay sold listing cards from the current page."""
    cards = await page.query_selector_all("li.s-item")
    results: List[Dict[str, Any]] = []

    for card in cards[:limit + 5]:  # fetch a few extra to account for promos
        # Skip "Shop on eBay" promo cards
        title_el = await card.query_selector(".s-item__title span[role='heading']")
        if title_el is None:
            title_el = await card.query_selector(".s-item__title")
        if title_el is None:
            continue

        title = (await title_el.inner_text()).strip()
        if title.lower().startswith("shop on ebay"):
            continue

        # Price
        price_el = await card.query_selector(".s-item__price")
        price_text = (await price_el.inner_text()).strip() if price_el else ""
        price = _extract_first_price(price_text)

        # Link
        link_el = await card.query_selector("a.s-item__link")
        url = (await link_el.get_attribute("href")) if link_el else ""

        # Image
        img_el = await card.query_selector(".s-item__image-wrapper img")
        image = (await img_el.get_attribute("src")) if img_el else ""

        # Sold indicator
        sold_el = await card.query_selector(".POSITIVE")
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
    """Search eBay sold listings for *query*.

    Uses cache if available, falls back gracefully on errors.
    """
    limit = caps.get("max_text_comps_fetched", 40)
    cache_key = key_query_to_comps(_SOURCE, query)

    # Check cache
    if cache is not None:
        try:
            cached = cache.get(cache_key)
            if cached is not None:
                log.debug("Cache hit for eBay query: %s", query)
                return [CompsRecord(**r) for r in cached][:limit]
        except Exception:
            log.debug("Cache read error", exc_info=True)

    try:
        url = (
            f"https://www.ebay.com/sch/i.html"
            f"?_nkw={quote_plus(query)}&LH_Sold=1&LH_Complete=1&_sop=13"
        )
        await browser.get(url)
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
        log.exception("eBay search_sold failed for query: %s", query)
        return []
