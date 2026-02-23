"""Bundle / lot / set detection for marketplace listing titles.

Scans listing titles for keywords and quantity patterns that indicate
the listing sells multiple items as a single unit (lots, bundles, sets,
packs, pairs, etc.).

Example usage::

    >>> from src.normalize.bundle import detect_bundle, tag_bundle
    >>> detect_bundle("Lot of 5 Vintage Pyrex Bowls")
    BundleResult(is_bundle=True, quantity=5, sale_type='lot')
    >>> detect_bundle("Sony WH-1000XM4 Headphones")
    BundleResult(is_bundle=False, quantity=1, sale_type='single')
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from ..core.models import CompsRecord


@dataclass(frozen=True)
class BundleResult:
    is_bundle: bool
    quantity: int
    sale_type: str  # lot | set | bundle | pack | pair | collection | multi | single


_PAIR_WORDS = {"pair", "pairs", "duo"}
_DOZEN_MAP = {"dozen": 12, "gross": 144}

# Ordered so the first match wins on sale_type classification.
_KEYWORD_PATTERNS: List[Tuple[re.Pattern[str], str, Optional[int]]] = [
    # "lot of N", "lot (N)", "N-lot"
    (re.compile(r"\blot\s+of\s+(\d+)\b", re.I), "lot", None),
    (re.compile(r"\b(\d+)\s*[-–]?\s*lot\b", re.I), "lot", None),
    (re.compile(r"\blot\b(?!\s*#|\s*\d{4,})", re.I), "lot", None),

    # "set of N"
    (re.compile(r"\bset\s+of\s+(\d+)\b", re.I), "set", None),
    (re.compile(r"\b(\d+)\s*[-–]?\s*(?:pc|piece|pcs|pieces)\s+set\b", re.I), "set", None),
    (re.compile(r"\bset\b", re.I), "set", None),

    # "bundle of N", standalone "bundle"
    (re.compile(r"\bbundle\s+of\s+(\d+)\b", re.I), "bundle", None),
    (re.compile(r"\b(\d+)\s*[-–]?\s*bundle\b", re.I), "bundle", None),
    (re.compile(r"\bbundle\b", re.I), "bundle", None),

    # "pack of N", "N-pack"
    (re.compile(r"\bpack\s+of\s+(\d+)\b", re.I), "pack", None),
    (re.compile(r"\b(\d+)\s*[-–]?\s*pack\b", re.I), "pack", None),

    # "pair / pairs"
    (re.compile(r"\bpairs?\b", re.I), "pair", 2),

    # "collection of N", standalone "collection"
    (re.compile(r"\bcollection\s+of\s+(\d+)\b", re.I), "collection", None),
    (re.compile(r"\bcollection\b", re.I), "collection", None),

    # "dozen", "gross"
    (re.compile(r"\bdozen\b", re.I), "multi", 12),
    (re.compile(r"\bgross\b", re.I), "multi", 144),
]

# Quantity-only patterns (no sale_type, just quantity evidence).
_QTY_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"\b(\d{1,3})\s*x\b", re.I),          # "3x", "3 x"
    re.compile(r"\bx\s*(\d{1,3})\b", re.I),           # "x3", "x 3"
    re.compile(r"\bqty[:\s]*(\d{1,3})\b", re.I),      # "qty 3", "qty: 3"
    re.compile(r"\b(\d{1,3})\s*(?:pcs|pieces|count|ct)\b", re.I),  # "3 pcs", "3 pieces"
    re.compile(r"\b(\d{1,3})\s+(?:for|each)\b", re.I),  # "3 for $10"
    re.compile(r"\((\d{1,3})\)", re.I),                # "(3)"
]

# Phrases whose "set"/"lot" is NOT a bundle indicator.
_FALSE_POSITIVE_GUARDS: List[re.Pattern[str]] = [
    re.compile(r"\blot\s*#\s*\d+", re.I),      # auction lot number "Lot #123"
    re.compile(r"\blot\s+\d{4,}", re.I),        # "Lot 20241" – catalog lot
    re.compile(r"\bsetting\b", re.I),           # "setting" contains "set"
    re.compile(r"\bsettings\b", re.I),
    re.compile(r"\bsunset\b", re.I),
    re.compile(r"\boffset\b", re.I),
    re.compile(r"\breset\b", re.I),
    re.compile(r"\bupset\b", re.I),
    re.compile(r"\bcloset\b", re.I),
]


def _is_false_positive(title: str, match: re.Match[str], keyword_type: str) -> bool:
    """Check if a keyword match is a false positive."""
    if keyword_type not in ("set", "lot"):
        return False

    start = max(0, match.start() - 10)
    end = min(len(title), match.end() + 10)
    window = title[start:end]

    for guard in _FALSE_POSITIVE_GUARDS:
        if guard.search(window):
            return True
    return False


def _extract_group_int(match: re.Match[str]) -> Optional[int]:
    """Pull the first captured group as int, or None."""
    for g in match.groups():
        if g is not None:
            try:
                val = int(g)
                if 2 <= val <= 999:
                    return val
            except ValueError:
                continue
    return None


def detect_bundle(title: str, existing_quantity: int = 1) -> BundleResult:
    """Analyse a listing title and return bundle classification.

    Parameters
    ----------
    title:
        Raw listing title text.
    existing_quantity:
        Quantity already parsed from structured listing data (e.g. API).
        If > 1, the listing is automatically flagged as a bundle.

    Returns
    -------
    BundleResult with is_bundle, quantity, and sale_type.
    """
    if existing_quantity > 1:
        return BundleResult(
            is_bundle=True,
            quantity=existing_quantity,
            sale_type="multi",
        )

    if not title or not title.strip():
        return BundleResult(is_bundle=False, quantity=1, sale_type="single")

    best_type: Optional[str] = None
    best_qty: Optional[int] = None

    for pattern, sale_type, fixed_qty in _KEYWORD_PATTERNS:
        m = pattern.search(title)
        if m is None:
            continue
        if _is_false_positive(title, m, sale_type):
            continue

        qty = fixed_qty or _extract_group_int(m)
        if best_type is None:
            best_type = sale_type
            best_qty = qty
        elif qty is not None and best_qty is None:
            best_qty = qty
        break  # first non-false-positive keyword wins

    # If no keyword matched, try quantity-only patterns.
    if best_type is None:
        for qp in _QTY_PATTERNS:
            m = qp.search(title)
            if m:
                qty = _extract_group_int(m)
                if qty is not None and qty >= 2:
                    best_type = "multi"
                    best_qty = qty
                    break

    if best_type is None:
        return BundleResult(is_bundle=False, quantity=1, sale_type="single")

    return BundleResult(
        is_bundle=True,
        quantity=best_qty if best_qty is not None else 1,
        sale_type=best_type,
    )


def tag_bundle(comp: CompsRecord) -> CompsRecord:
    """Detect bundle/lot from a CompsRecord's title and update its fields.

    Mutates ``comp.is_bundle``, ``comp.quantity``, and ``comp.sale_type``
    in place (Pydantic v2 model_config allows this).

    Returns the same CompsRecord for chaining convenience.
    """
    result = detect_bundle(comp.title, existing_quantity=comp.quantity)
    comp.is_bundle = result.is_bundle
    comp.quantity = result.quantity
    comp.sale_type = result.sale_type
    return comp


def tag_bundles(comps: List[CompsRecord]) -> List[CompsRecord]:
    """Apply bundle detection to every comp in the list (in place)."""
    for c in comps:
        tag_bundle(c)
    return comps
