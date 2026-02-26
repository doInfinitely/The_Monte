from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any, Dict, List

from ..core.models import ListingJSON, PricingSummary
from ..core.schema import fix_etsy_listing

log = logging.getLogger(__name__)


async def generate_listing_llm(
    image_path: str,
    system_prompt: str,
    id_candidates: List[Dict[str, Any]],
    pricing: PricingSummary,
    comps_summary: List[Dict[str, Any]],
) -> ListingJSON:
    """Generate an Etsy listing using OpenAI gpt-4o vision.

    Falls back to rule-based ``generate_listing()`` on any error.
    """
    try:
        import openai
    except ImportError:
        log.warning("openai package not installed, falling back to rule-based listing")
        return generate_listing(id_candidates, pricing, comps_summary)

    try:
        img_data = Path(image_path).read_bytes()
        img_b64 = base64.b64encode(img_data).decode("utf-8")
        suffix = Path(image_path).suffix.lower().lstrip(".")
        mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                "webp": "image/webp", "gif": "image/gif"}.get(suffix, "image/jpeg")

        context_parts = []
        if id_candidates:
            context_parts.append(f"Item identifications: {json.dumps(id_candidates[:5], default=str)}")
        context_parts.append(
            f"Pricing: median={pricing.median}, recommended={pricing.recommended}, "
            f"confidence={pricing.confidence:.2f} ({pricing.confidence_label})"
        )
        if comps_summary:
            context_parts.append(f"Recent comparable sales: {json.dumps(comps_summary[:5], default=str)}")

        user_text = "\n\n".join(context_parts)

        client = openai.AsyncOpenAI()
        resp = await client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{img_b64}"}},
                        {"type": "text", "text": user_text},
                    ],
                },
            ],
            response_format={"type": "json_object"},
            max_tokens=2048,
            temperature=0.4,
        )

        raw = resp.choices[0].message.content or "{}"
        data = json.loads(raw)

        listing = ListingJSON(
            title=data.get("title", ""),
            description=data.get("description", ""),
            tags=data.get("tags", []),
            materials=data.get("materials", []),
            flaws=data.get("flaws", []),
            category_hints=data.get("category_hints", []),
        )
        return fix_etsy_listing(listing)

    except Exception:
        log.exception("LLM listing generation failed, falling back to rule-based")
        return generate_listing(id_candidates, pricing, comps_summary)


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
