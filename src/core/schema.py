"""Validation helpers and Etsy listing fixer.

Demo usage::

    >>> from src.core.models import RunResult, ListingJSON
    >>> from src.core.schema import validate_run_result, fix_etsy_listing
    >>> rr = RunResult(run_id="demo")
    >>> ok, errors = validate_run_result(rr)
    >>> ok
    False
    >>> "missing listing" in errors
    True
"""

from __future__ import annotations

import re
from typing import List, Tuple

from .models import (
    ETSY_TAG_COUNT,
    ETSY_TAG_MAX_LEN,
    ETSY_TITLE_MAX,
    ListingJSON,
    RunResult,
)


def validate_run_result(rr: RunResult) -> Tuple[bool, List[str]]:
    """Check a RunResult for structural / semantic issues.

    Returns (is_valid, list_of_error_strings).
    """
    errors: List[str] = []

    if rr.listing is None:
        errors.append("missing listing")
    if rr.pricing is None:
        errors.append("missing pricing")

    if rr.sold_comps_kept > rr.caps.max_comps_kept:
        errors.append(
            f"sold_comps_kept ({rr.sold_comps_kept}) exceeds "
            f"max_comps_kept ({rr.caps.max_comps_kept})"
        )

    if rr.image_compares > rr.caps.max_image_compares:
        errors.append(
            f"image_compares ({rr.image_compares}) exceeds "
            f"max_image_compares ({rr.caps.max_image_compares})"
        )

    if rr.sold_comps_kept > rr.sold_comps_found:
        errors.append(
            f"sold_comps_kept ({rr.sold_comps_kept}) exceeds "
            f"sold_comps_found ({rr.sold_comps_found})"
        )

    if rr.completed_e2e and rr.listing is None:
        errors.append("completed_e2e is True but listing is None")

    if rr.listing is not None:
        listing_ok, listing_errs = _validate_listing(rr.listing)
        if not listing_ok:
            errors.extend(listing_errs)
            rr.json_valid = False
        else:
            rr.json_valid = True

    return (len(errors) == 0, errors)


def _validate_listing(listing: ListingJSON) -> Tuple[bool, List[str]]:
    """Validate a ListingJSON against Etsy constraints (without fixing)."""
    errors: List[str] = []

    if not listing.title.strip():
        errors.append("listing title is empty")
    elif len(listing.title) > ETSY_TITLE_MAX:
        errors.append(
            f"listing title too long ({len(listing.title)} > {ETSY_TITLE_MAX})"
        )

    if len(listing.tags) != ETSY_TAG_COUNT:
        errors.append(
            f"listing must have exactly {ETSY_TAG_COUNT} tags "
            f"(has {len(listing.tags)})"
        )
    for i, tag in enumerate(listing.tags):
        if len(tag) > ETSY_TAG_MAX_LEN:
            errors.append(f"tag[{i}] exceeds {ETSY_TAG_MAX_LEN} chars")

    if not listing.materials:
        errors.append("listing materials is empty")

    if not listing.description.strip():
        errors.append("listing description is empty")

    return (len(errors) == 0, errors)


# ---------------------------------------------------------------------------
# Etsy listing fixer
# ---------------------------------------------------------------------------

_MULTI_SPACE = re.compile(r"\s+")


def fix_etsy_listing(listing: ListingJSON) -> ListingJSON:
    """Best-effort fix of a ListingJSON to satisfy Etsy constraints.

    - Title: trimmed, truncated to 140 chars.
    - Tags: deduplicated (case-insensitive), truncated to 20 chars each,
      padded to exactly 13 entries.
    - Materials: at least ["unknown"].
    - Flaws: at least one default entry.
    - Description: stripped of leading/trailing whitespace, collapsed runs
      of whitespace.
    """
    title = _MULTI_SPACE.sub(" ", listing.title).strip()
    if len(title) > ETSY_TITLE_MAX:
        title = title[:ETSY_TITLE_MAX].rstrip()

    tags: List[str] = []
    seen: set[str] = set()
    for t in listing.tags:
        tt = t.strip()
        if not tt:
            continue
        if len(tt) > ETSY_TAG_MAX_LEN:
            tt = tt[:ETSY_TAG_MAX_LEN].rstrip()
        key = tt.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tt)
        if len(tags) == ETSY_TAG_COUNT:
            break

    while len(tags) < ETSY_TAG_COUNT:
        tags.append(f"tag{len(tags) + 1}")

    materials = [m.strip() for m in listing.materials if m.strip()]
    if not materials:
        materials = ["unknown"]

    flaws = [f.strip() for f in listing.flaws if f.strip()]
    if not flaws:
        flaws = ["No obvious flaws observed in photo; please verify."]

    description = listing.description.strip()
    if not description:
        description = "No description provided."

    return ListingJSON(
        title=title,
        description=description,
        tags=tags,
        materials=materials,
        flaws=flaws,
        category_hints=listing.category_hints,
    )
