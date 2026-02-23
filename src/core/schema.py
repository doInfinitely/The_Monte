from __future__ import annotations

from typing import List, Tuple
from .models import ListingJSON, RunResult


def validate_run_result(rr: RunResult) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    if rr.listing is None:
        errors.append("missing listing")
    if rr.pricing is None:
        errors.append("missing pricing")
    return (len(errors) == 0, errors)


def fix_etsy_listing(listing: ListingJSON) -> ListingJSON:
    title = listing.title.strip()
    if len(title) > 140:
        title = title[:140].rstrip()

    tags = []
    seen = set()
    for t in listing.tags:
        tt = t.strip()
        if not tt:
            continue
        if len(tt) > 20:
            tt = tt[:20].rstrip()
        key = tt.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tt)
        if len(tags) == 13:
            break

    while len(tags) < 13:
        tags.append(f"tag{len(tags)+1}")

    materials = [m.strip() for m in listing.materials if m.strip()]
    if not materials:
        materials = ["unknown"]

    flaws = [f.strip() for f in listing.flaws if f.strip()]
    if len(flaws) == 0:
        flaws = ["No obvious flaws observed in photo; please verify."]

    return ListingJSON(
        title=title,
        description=listing.description.strip(),
        tags=tags,
        materials=materials,
        flaws=flaws,
        category_hints=listing.category_hints,
    )
