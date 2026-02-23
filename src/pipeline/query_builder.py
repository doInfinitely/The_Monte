from __future__ import annotations

from typing import Any, Dict, List


def build_queries(id_candidates: List[Dict[str, Any]]) -> List[str]:
    top = id_candidates[0]["name"] if id_candidates else "unknown item"
    return [top]
