from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, List

from ..core.models import RunResult, CapsConfig
from ..core.config import settings
from ..scrapers.browser import PlaywrightBrowserSession
from ..scrapers import ebay, mercari, poshmark
from ..normalize.filter_rank import filter_and_rank
from .fast_id import fast_id_candidates
from .query_builder import build_queries
from .pricing import compute_pricing
from .listing import generate_listing, generate_listing_llm


async def run_flow_with_prompt(
    image_path: str,
    system_prompt: str,
    caps: CapsConfig | None = None,
) -> RunResult:
    """Run the full pipeline using an LLM-generated listing via ``system_prompt``.

    Same stages as ``run_flow()`` but calls ``generate_listing_llm()`` for the
    listing step, passing ``system_prompt`` through to the OpenAI vision endpoint.
    """
    caps = caps or CapsConfig(
        max_text_comps_fetched=settings.max_text_comps_fetched,
        max_comps_kept=settings.max_comps_kept,
        max_image_compares=settings.max_image_compares,
    )

    run_id = str(uuid.uuid4())
    t0 = time.time()

    rr = RunResult(run_id=run_id, caps=caps)

    # Stage A: ID fast path
    t_id0 = time.time()
    rr.id_candidates = await fast_id_candidates(image_path)
    rr.timings.id_ms = int((time.time() - t_id0) * 1000)

    # Stage B: comps fetch
    queries = build_queries(rr.id_candidates)
    query = queries[0] if queries else "unknown item"

    comps: List[Any] = []
    async with PlaywrightBrowserSession(headless=True) as browser:
        comps += await ebay.search_sold(query, caps.model_dump(), cache=None, browser=browser)
        comps += await mercari.search_sold(query, caps.model_dump(), cache=None, browser=browser)
        comps += await poshmark.search_sold(query, caps.model_dump(), cache=None, browser=browser)

    rr.sold_comps_found = len([c for c in comps if c.status == "sold"])
    comps_kept = filter_and_rank(comps, caps)
    rr.comps = comps_kept
    rr.sold_comps_kept = len([c for c in comps_kept if c.status == "sold"])

    # Stage E: pricing
    t_p0 = time.time()
    rr.pricing = compute_pricing(comps_kept)
    rr.timings.price_ms = int((time.time() - t_p0) * 1000)

    # Stage F: listing (LLM-powered)
    t_l0 = time.time()
    comps_summary = [
        {"title": c.title, "price": c.total_price_usd, "source": c.source, "condition": c.condition_grade}
        for c in comps_kept[:10]
    ]
    rr.listing = await generate_listing_llm(
        image_path=image_path,
        system_prompt=system_prompt,
        id_candidates=rr.id_candidates,
        pricing=rr.pricing,
        comps_summary=comps_summary,
    )
    rr.timings.listing_ms = int((time.time() - t_l0) * 1000)

    rr.timings.total_ms = int((time.time() - t0) * 1000)
    rr.completed_e2e = True
    rr.json_valid = True
    return rr


async def run_flow(image_path: str, caps: CapsConfig | None = None) -> RunResult:
    caps = caps or CapsConfig(
        max_text_comps_fetched=settings.max_text_comps_fetched,
        max_comps_kept=settings.max_comps_kept,
        max_image_compares=settings.max_image_compares,
    )

    run_id = str(uuid.uuid4())
    t0 = time.time()

    rr = RunResult(run_id=run_id, caps=caps)

    # Stage A: ID fast path
    t_id0 = time.time()
    rr.id_candidates = await fast_id_candidates(image_path)
    rr.timings.id_ms = int((time.time() - t_id0) * 1000)

    # Stage B: comps fetch (stub)
    queries = build_queries(rr.id_candidates)
    query = queries[0] if queries else "unknown item"

    comps: List[Any] = []
    async with PlaywrightBrowserSession(headless=True) as browser:
        comps += await ebay.search_sold(query, caps.model_dump(), cache=None, browser=browser)
        comps += await mercari.search_sold(query, caps.model_dump(), cache=None, browser=browser)
        comps += await poshmark.search_sold(query, caps.model_dump(), cache=None, browser=browser)

    rr.sold_comps_found = len([c for c in comps if c.status == "sold"])
    comps_kept = filter_and_rank(comps, caps)
    rr.comps = comps_kept
    rr.sold_comps_kept = len([c for c in comps_kept if c.status == "sold"])

    # Stage E: pricing
    t_p0 = time.time()
    rr.pricing = compute_pricing(comps_kept)
    rr.timings.price_ms = int((time.time() - t_p0) * 1000)

    # Stage F: listing
    t_l0 = time.time()
    rr.listing = generate_listing(rr.id_candidates, rr.pricing, comps_summary=[])
    rr.timings.listing_ms = int((time.time() - t_l0) * 1000)

    rr.timings.total_ms = int((time.time() - t0) * 1000)
    rr.completed_e2e = True
    rr.json_valid = True  # CORE role will make this real
    return rr
