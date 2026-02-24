"""Deduplication for CompsRecord lists.

Two strategies:
1. **Exact** — same (source, listing_id) pair is a guaranteed duplicate.
2. **Fuzzy title** — across sources, very similar titles at the same price
   point likely describe the same physical item.  Uses stdlib
   ``difflib.SequenceMatcher`` so there are no extra dependencies.

Example usage (also serves as the "demo entrypoint" required by Role 11):

    >>> from src.normalize.dedupe import dedupe
    >>> unique = dedupe(comps, fuzzy=True, title_threshold=0.85)
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

from ..core.models import CompsRecord


def _normalize_title(title: str) -> str:
    """Lower-case, strip accents, collapse whitespace, drop non-alnum."""
    text = unicodedata.normalize("NFKD", title)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower()
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _pick_better(a: CompsRecord, b: CompsRecord) -> CompsRecord:
    """Return the record with stronger evidence; break ties by more price data."""
    if a.proof_confidence != b.proof_confidence:
        return a if a.proof_confidence > b.proof_confidence else b
    a_price_fields = sum(
        1 for v in (a.item_price, a.shipping_price, a.total_price) if v is not None
    )
    b_price_fields = sum(
        1 for v in (b.item_price, b.shipping_price, b.total_price) if v is not None
    )
    return a if a_price_fields >= b_price_fields else b


def _title_similarity(a: str, b: str) -> float:
    """Ratio similarity between two already-normalized titles."""
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _prices_close(a: CompsRecord, b: CompsRecord, tolerance: float = 0.10) -> bool:
    """True when both records have a total_price within *tolerance* of each other."""
    pa = a.total_price
    pb = b.total_price
    if pa is None or pb is None:
        return True  # can't disprove — treat as possibly same
    if pa == 0 and pb == 0:
        return True
    denom = max(abs(pa), abs(pb))
    if denom == 0:
        return True
    return abs(pa - pb) / denom <= tolerance


def dedupe_exact(comps: List[CompsRecord]) -> List[CompsRecord]:
    """Remove records that share the same ``(source, listing_id)`` pair.

    When duplicates exist the record with higher ``proof_confidence`` wins.
    Original ordering (of winners) is preserved.
    """
    best: Dict[Tuple[str, str], CompsRecord] = {}
    order: Dict[Tuple[str, str], int] = {}

    for idx, rec in enumerate(comps):
        key = (rec.source, rec.listing_id)
        if key in best:
            best[key] = _pick_better(best[key], rec)
        else:
            best[key] = rec
            order[key] = idx

    return [best[k] for k in sorted(order, key=order.get)]  # type: ignore[arg-type]


def dedupe_fuzzy_title(
    comps: List[CompsRecord],
    title_threshold: float = 0.85,
    price_tolerance: float = 0.10,
) -> List[CompsRecord]:
    """Drop cross-source near-duplicate titles at similar price points.

    Only compares records from *different* sources — same-source duplicates
    should already be removed by :func:`dedupe_exact`.
    """
    if title_threshold <= 0:
        return list(comps)

    norm_cache: Dict[int, str] = {}

    def _get_norm(rec: CompsRecord) -> str:
        rid = id(rec)
        if rid not in norm_cache:
            norm_cache[rid] = _normalize_title(rec.title)
        return norm_cache[rid]

    kept: List[CompsRecord] = []
    dropped_ids: set = set()

    for i, rec in enumerate(comps):
        if id(rec) in dropped_ids:
            continue
        nt = _get_norm(rec)
        winner = rec
        for j in range(i + 1, len(comps)):
            other = comps[j]
            if id(other) in dropped_ids:
                continue
            if other.source == winner.source:
                continue
            nt_other = _get_norm(other)
            if (
                _title_similarity(nt, nt_other) >= title_threshold
                and _prices_close(winner, other, price_tolerance)
            ):
                better = _pick_better(winner, other)
                if better is other:
                    dropped_ids.add(id(winner))
                    winner = other
                    nt = nt_other
                else:
                    dropped_ids.add(id(other))
        if id(winner) not in dropped_ids:
            kept.append(winner)
            if winner is not rec:
                dropped_ids.add(id(rec))

    return kept


def dedupe(
    comps: List[CompsRecord],
    *,
    fuzzy: bool = False,
    title_threshold: float = 0.85,
    price_tolerance: float = 0.10,
) -> List[CompsRecord]:
    """Full deduplication pipeline.

    1. Exact dedup on ``(source, listing_id)``.
    2. Optionally, fuzzy title dedup across sources.

    Parameters
    ----------
    comps:
        Input records — not mutated.
    fuzzy:
        Enable cross-source fuzzy title matching.
    title_threshold:
        Minimum ``SequenceMatcher.ratio()`` to consider titles duplicated
        (only used when *fuzzy* is True).
    price_tolerance:
        Max relative price difference for fuzzy matches (0.10 = 10 %).
    """
    result = dedupe_exact(comps)
    if fuzzy:
        result = dedupe_fuzzy_title(result, title_threshold, price_tolerance)
    return result
