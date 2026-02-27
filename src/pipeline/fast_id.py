from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any, Dict, List

log = logging.getLogger(__name__)

_STUB_CANDIDATES: List[Dict[str, Any]] = [
    {"name": "unknown item", "brand": None, "model": None, "confidence": 0.2},
    {"name": "generic item", "brand": None, "model": None, "confidence": 0.1},
]

_SYSTEM_PROMPT = (
    "You are a product identification expert. Given an image, identify the item(s) shown. "
    "Return a JSON array of candidates, each with keys: name (str), brand (str or null), "
    "model (str or null), confidence (float 0-1). Return at most 5 candidates sorted by "
    "confidence descending. Example: [{\"name\": \"Nike Air Max 90\", \"brand\": \"Nike\", "
    "\"model\": \"Air Max 90\", \"confidence\": 0.92}]"
)


async def fast_id_candidates(image_path: str) -> List[Dict[str, Any]]:
    """Identify item(s) in an image using OpenAI gpt-4o vision.

    Falls back to ``_STUB_CANDIDATES`` on any error, missing openai package,
    or missing file.
    """
    try:
        import openai
    except ImportError:
        log.warning("openai package not installed, returning stub candidates")
        return list(_STUB_CANDIDATES)

    try:
        path = Path(image_path)
        if not path.is_file():
            log.warning("Image file not found: %s, returning stub candidates", image_path)
            return list(_STUB_CANDIDATES)

        img_data = path.read_bytes()
        img_b64 = base64.b64encode(img_data).decode("utf-8")
        suffix = path.suffix.lower().lstrip(".")
        mime = {
            "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "png": "image/png", "webp": "image/webp",
            "gif": "image/gif",
        }.get(suffix, "image/jpeg")

        client = openai.AsyncOpenAI()
        resp = await client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{img_b64}"}},
                        {"type": "text", "text": "Identify this item."},
                    ],
                },
            ],
            response_format={"type": "json_object"},
            max_tokens=1024,
            temperature=0.3,
        )

        raw = resp.choices[0].message.content or "[]"
        data = json.loads(raw)

        # Handle: bare [...], wrapped {"candidates": [...]}, or single {"name": ...}
        if isinstance(data, dict):
            if "candidates" in data:
                candidates = data["candidates"]
            elif "items" in data:
                candidates = data["items"]
            elif "name" in data:
                # Single candidate returned as a flat object
                candidates = [data]
            else:
                candidates = []
        elif isinstance(data, list):
            candidates = data
        else:
            log.warning("Unexpected response type: %s", type(data))
            return list(_STUB_CANDIDATES)

        # Validate each candidate has at least a name
        valid = []
        for c in candidates:
            if not isinstance(c, dict) or not c.get("name"):
                continue
            valid.append({
                "name": str(c["name"]),
                "brand": c.get("brand") or None,
                "model": c.get("model") or None,
                "confidence": float(c.get("confidence", 0.5)),
            })

        if not valid:
            log.warning("No valid candidates in response, returning stub")
            return list(_STUB_CANDIDATES)

        # Sort by confidence desc, cap at 5
        valid.sort(key=lambda x: x["confidence"], reverse=True)
        return valid[:5]

    except Exception:
        log.exception("fast_id_candidates failed, returning stub candidates")
        return list(_STUB_CANDIDATES)
