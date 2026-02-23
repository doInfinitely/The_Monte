"""Filter + Rank pipeline for sold-comps records.

Orchestrates bundle removal, deduplication, scoring, and cap enforcement
into a single deterministic pipeline that produces the final ranked set of
comps to feed into the pricing stage.

Pipeline stages (in order):
  1. **Sold filter**       — drop non-sold listings
  2. **Bundle removal**    — tag and exclude bundles/lots/sets
  3. **Deduplication**     — exact (source, listing_id) + optional fuzzy title
  4. **Scoring**           — text relevance + final match score against query
  5. **Deterministic sort** — by final_match_score desc, then (source, listing_id) asc
  6. **Cap enforcement**   — keep at most ``max_comps_kept``
  7. **Mark included**     — set ``included_in_stats = True`` on survivors

Example usage::

    >>> from src.normalize.filter_rank import filter_and_rank
    >>> from src.core.models import CapsConfig
    >>> kept = filter_and_rank(comps, CapsConfig(max_comps_kept=20), query="Sony WH-1000XM4")
"""

from __future__ import annotations

from typing import List, Optional

from ..core.models import CapsConfig, CompsRecord
from .bundle import tag_bundles
from .dedupe import dedupe
from .score import score_comps_batch


def _sort_key(comp: CompsRecord) -> tuple:
    """Deterministic sort: highest score first, then alphabetical tiebreaker."""
    return (-comp.final_match_score, comp.source, comp.listing_id)


def filter_and_rank(
    comps: List[CompsRecord],
    caps: CapsConfig,
    *,
    query: Optional[str] = None,
    remove_bundles: bool = True,
    fuzzy_dedupe: bool = False,
    title_threshold: float = 0.85,
    price_tolerance: float = 0.10,
    min_score: float = 0.0,
) -> List[CompsRecord]:
    """Run the full filter-and-rank pipeline.

    Parameters
    ----------
    comps:
        Raw CompsRecord list from scrapers / aggregator.
    caps:
        Caps configuration controlling ``max_comps_kept``.
    query:
        Original search query for relevance scoring.  When *None*, scoring
        is skipped and comps retain their existing scores.
    remove_bundles:
        If True, tag bundles and exclude ``is_bundle=True`` records.
    fuzzy_dedupe:
        If True, also run cross-source fuzzy-title dedup (slower).
    title_threshold:
        Minimum title similarity for fuzzy dedup (0.0–1.0).
    price_tolerance:
        Maximum relative price gap for fuzzy dedup (0.10 = 10 %).
    min_score:
        Drop comps whose ``final_match_score`` falls below this threshold.
        Only applied when *query* is provided.

    Returns
    -------
    Deterministically ordered list of at most ``caps.max_comps_kept``
    CompsRecord objects, each with ``included_in_stats = True``.
    """
    for c in comps:
        c.included_in_stats = False

    # 1. Keep only sold listings
    sold = [c for c in comps if c.status == "sold"]
    if not sold:
        return []

    # 2. Bundle tagging + removal
    if remove_bundles:
        tag_bundles(sold)
        sold = [c for c in sold if not c.is_bundle]
        if not sold:
            return []

    # 3. Deduplication
    unique = dedupe(
        sold,
        fuzzy=fuzzy_dedupe,
        title_threshold=title_threshold,
        price_tolerance=price_tolerance,
    )
    if not unique:
        return []

    # 4. Scoring (only when query is provided)
    if query:
        scored = score_comps_batch(unique, query)
    else:
        scored = unique

    # 5. Apply minimum score threshold (only meaningful when scored)
    if query and min_score > 0:
        scored = [c for c in scored if c.final_match_score >= min_score]

    # 6. Deterministic sort
    scored.sort(key=_sort_key)

    # 7. Cap enforcement
    kept = scored[: caps.max_comps_kept]

    # 8. Mark survivors
    for c in kept:
        c.included_in_stats = True

    return kept
