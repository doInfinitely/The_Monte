from __future__ import annotations

from typing import Any, Dict, List


async def fast_id_candidates(image_path: str) -> List[Dict[str, Any]]:
    # TODO: real vision+tooling
    return [
        {"name": "unknown item", "brand": None, "model": None, "confidence": 0.2},
        {"name": "generic item", "brand": None, "model": None, "confidence": 0.1},
    ]
