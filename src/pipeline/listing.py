from __future__ import annotations

from typing import Any, Dict, List
from ..core.models import ListingJSON, PricingSummary
from ..core.schema import fix_etsy_listing


def generate_listing(
    id_candidates: List[Dict[str, Any]],
    pricing: PricingSummary,
    comps_summary: List[Dict[str, Any]],
) -> ListingJSON:
    title = (id_candidates[0]["name"] if id_candidates else "Listing") or "Listing"
    desc = f"Priced using sold comps. Recommended: {pricing.recommended} {pricing.currency}."
    listing = ListingJSON(
        title=title,
        description=desc,
        tags=[
            "vintage","gift","sale","handmade","etsy","decor","style","rare",
            "collectible","unique","home","art","shop"
        ],
        materials=["unknown"],
        flaws=[],
        category_hints=[],
    )
    return fix_etsy_listing(listing)
