from __future__ import annotations

import re
from typing import Any, Dict, List


def build_queries(
    id_candidates: List[Dict[str, Any]],
    *,
    max_queries: int = 6,
) -> List[str]:
    """Build search queries from identification candidates.

    Per candidate (sorted by confidence desc), generates queries from most
    specific to broadest:
      1. brand + model + name
      2. name + brand
      3. name + model
      4. name alone

    Deduplicates case-insensitive, collapses whitespace, caps at *max_queries*.
    """
    if not id_candidates:
        return ["unknown item"]

    # Sort by confidence descending
    sorted_cands = sorted(
        id_candidates,
        key=lambda c: float(c.get("confidence", 0)),
        reverse=True,
    )

    seen: set[str] = set()
    queries: List[str] = []

    for cand in sorted_cands:
        name = (cand.get("name") or "").strip()
        brand = (cand.get("brand") or "").strip()
        model = (cand.get("model") or "").strip()

        if not name:
            continue

        # Generate query variants from most specific to broadest
        variants: List[str] = []
        if brand and model:
            variants.append(f"{brand} {model} {name}")
        if brand:
            variants.append(f"{name} {brand}")
        if model:
            variants.append(f"{name} {model}")
        variants.append(name)

        for v in variants:
            normalized = _normalize(v)
            key = normalized.lower()
            if key and key not in seen:
                seen.add(key)
                queries.append(normalized)
                if len(queries) >= max_queries:
                    return queries

    return queries if queries else ["unknown item"]


def _normalize(text: str) -> str:
    """Collapse whitespace and strip."""
    return re.sub(r"\s+", " ", text).strip()
