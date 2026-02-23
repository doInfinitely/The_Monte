from __future__ import annotations

from typing import Dict, List
from datetime import datetime, timezone
from ..core.models import CompsRecord


async def search_sold(query: str, caps: Dict[str, int], cache, browser) -> List[CompsRecord]:
    # TODO: implement real scraping + caching + proof fields
    now = datetime.now(timezone.utc).isoformat()
    return [
        CompsRecord(
            source="poshmark",
            listing_id="stub",
            url="https://example.com",
            status="sold",
            scraped_at=now,
            title="STUB poshmark sold comp for: " + query,
            currency="USD",
            item_price=10.0,
            shipping_price=0.0,
            total_price=10.0,
            total_price_usd=10.0,
            image_urls=[],
            sold_indicator_text="Sold",
            sold_price_evidence_text="$10.00",
            proof_confidence=0.1,
        )
    ][: caps.get("max_text_comps_fetched", 40)]
