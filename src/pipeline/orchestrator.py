from __future__ import annotations

import logging
import time
import uuid
from typing import Any, List, Optional

from ..cache import SQLiteCache
from ..core.config import settings
from ..core.models import RunResult, CapsConfig
from ..core.schema import validate_run_result
from ..scrapers.browser import PlaywrightBrowserSession
from ..scrapers import ebay, mercari, poshmark
from ..normalize.filter_rank import filter_and_rank
from .fast_id import fast_id_candidates
from .query_builder import build_queries
from .pricing import compute_pricing
from .listing import generate_listing, generate_listing_llm
from .stream import StreamEmitter

log = logging.getLogger(__name__)


def _make_cache() -> SQLiteCache:
    """Create a SQLiteCache instance with configured TTL path."""
    return SQLiteCache()


async def run_flow_with_prompt(
    image_path: str,
    system_prompt: str,
    caps: CapsConfig | None = None,
    *,
    emitter: Optional[StreamEmitter] = None,
    cache: Optional[Any] = None,
) -> RunResult:
    """Run the full pipeline using an LLM-generated listing via ``system_prompt``.

    Same stages as ``run_flow()`` but calls ``generate_listing_llm()`` for the
    listing step, passing ``system_prompt`` through to the OpenAI vision endpoint.

    Parameters
    ----------
    emitter : StreamEmitter, optional
        If provided, SSE events are emitted for each pipeline stage.
    cache : cache instance, optional
        If provided, used for scraper caching. Otherwise a new SQLiteCache
        is created.
    """
    caps = caps or CapsConfig(
        max_text_comps_fetched=settings.max_text_comps_fetched,
        max_comps_kept=settings.max_comps_kept,
        max_image_compares=settings.max_image_compares,
    )

    run_id = str(uuid.uuid4())
    t0 = time.time()

    rr = RunResult(run_id=run_id, caps=caps)
    cache = cache if cache is not None else _make_cache()

    if emitter:
        emitter.run_start(run_id=run_id, image_path=image_path)

    # Stage A: ID fast path
    if emitter:
        emitter.stage_start("id")
    t_id0 = time.time()
    try:
        rr.id_candidates = await fast_id_candidates(image_path)
        rr.timings.id_ms = int((time.time() - t_id0) * 1000)
        if emitter:
            emitter.stage_complete("id", candidates=len(rr.id_candidates))
    except Exception as exc:
        rr.timings.id_ms = int((time.time() - t_id0) * 1000)
        rr.error_stage = "id"
        rr.error_code = "id_failed"
        if emitter:
            emitter.stage_error("id", error=str(exc))
            emitter.run_error(run_id=run_id, error=str(exc))
        return rr

    # Stage B: comps fetch
    if emitter:
        emitter.stage_start("comps")
    queries = build_queries(rr.id_candidates)
    query = queries[0] if queries else "unknown item"

    comps: List[Any] = []
    try:
        caps_dict = caps.model_dump()
        async with PlaywrightBrowserSession(headless=True) as browser:
            comps += await ebay.search_sold(query, caps_dict, cache=cache, browser=browser)
            if emitter:
                emitter.progress("comps", pct=0.33, source="ebay", count=len(comps))
            comps += await mercari.search_sold(query, caps_dict, cache=cache, browser=browser)
            if emitter:
                emitter.progress("comps", pct=0.66, source="mercari", count=len(comps))
            comps += await poshmark.search_sold(query, caps_dict, cache=cache, browser=browser)
            if emitter:
                emitter.progress("comps", pct=1.0, source="poshmark", count=len(comps))
    except Exception as exc:
        log.exception("Browser session failed")
        rr.error_stage = "comps"
        rr.error_code = "scraper_timeout"
        if emitter:
            emitter.stage_error("comps", error=str(exc))
            emitter.run_error(run_id=run_id, error=str(exc))
        return rr

    rr.sold_comps_found = len([c for c in comps if c.status == "sold"])
    if emitter:
        emitter.stage_complete("comps", found=rr.sold_comps_found)

    # Stage C: normalize
    if emitter:
        emitter.stage_start("normalize")
    comps_kept = filter_and_rank(comps, caps)
    rr.comps = comps_kept
    rr.sold_comps_kept = len([c for c in comps_kept if c.status == "sold"])
    if emitter:
        emitter.stage_complete("normalize", kept=rr.sold_comps_kept)

    # Stage D: pricing
    if emitter:
        emitter.stage_start("pricing")
    t_p0 = time.time()
    rr.pricing = compute_pricing(comps_kept)
    rr.timings.price_ms = int((time.time() - t_p0) * 1000)
    if emitter:
        emitter.stage_complete("pricing", median=rr.pricing.median,
                               recommended=rr.pricing.recommended)

    # Stage E: listing (LLM-powered)
    if emitter:
        emitter.stage_start("listing")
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
    if emitter:
        emitter.stage_complete("listing")

    rr.timings.total_ms = int((time.time() - t0) * 1000)
    rr.completed_e2e = True

    # Populate cache stats into cost metrics
    try:
        snap = cache.stats.snapshot()
        rr.cost.cache_hits = snap.get("hits", {})
        rr.cost.cache_misses = snap.get("misses", {})
    except Exception:
        pass

    # Validate and set json_valid
    validate_run_result(rr)

    if emitter:
        emitter.run_complete(run_id=run_id)

    return rr


async def run_flow(
    image_path: str,
    caps: CapsConfig | None = None,
    *,
    emitter: Optional[StreamEmitter] = None,
    cache: Optional[Any] = None,
) -> RunResult:
    """Run the full pipeline with rule-based listing generation.

    Parameters
    ----------
    emitter : StreamEmitter, optional
        If provided, SSE events are emitted for each pipeline stage.
    cache : cache instance, optional
        If provided, used for scraper caching. Otherwise a new SQLiteCache
        is created.
    """
    caps = caps or CapsConfig(
        max_text_comps_fetched=settings.max_text_comps_fetched,
        max_comps_kept=settings.max_comps_kept,
        max_image_compares=settings.max_image_compares,
    )

    run_id = str(uuid.uuid4())
    t0 = time.time()

    rr = RunResult(run_id=run_id, caps=caps)
    cache = cache if cache is not None else _make_cache()

    if emitter:
        emitter.run_start(run_id=run_id, image_path=image_path)

    # Stage A: ID fast path
    if emitter:
        emitter.stage_start("id")
    t_id0 = time.time()
    try:
        rr.id_candidates = await fast_id_candidates(image_path)
        rr.timings.id_ms = int((time.time() - t_id0) * 1000)
        if emitter:
            emitter.stage_complete("id", candidates=len(rr.id_candidates))
    except Exception as exc:
        rr.timings.id_ms = int((time.time() - t_id0) * 1000)
        rr.error_stage = "id"
        rr.error_code = "id_failed"
        if emitter:
            emitter.stage_error("id", error=str(exc))
            emitter.run_error(run_id=run_id, error=str(exc))
        return rr

    # Stage B: comps fetch
    if emitter:
        emitter.stage_start("comps")
    queries = build_queries(rr.id_candidates)
    query = queries[0] if queries else "unknown item"

    comps: List[Any] = []
    try:
        caps_dict = caps.model_dump()
        async with PlaywrightBrowserSession(headless=True) as browser:
            comps += await ebay.search_sold(query, caps_dict, cache=cache, browser=browser)
            if emitter:
                emitter.progress("comps", pct=0.33, source="ebay", count=len(comps))
            comps += await mercari.search_sold(query, caps_dict, cache=cache, browser=browser)
            if emitter:
                emitter.progress("comps", pct=0.66, source="mercari", count=len(comps))
            comps += await poshmark.search_sold(query, caps_dict, cache=cache, browser=browser)
            if emitter:
                emitter.progress("comps", pct=1.0, source="poshmark", count=len(comps))
    except Exception as exc:
        log.exception("Browser session failed")
        rr.error_stage = "comps"
        rr.error_code = "scraper_timeout"
        if emitter:
            emitter.stage_error("comps", error=str(exc))
            emitter.run_error(run_id=run_id, error=str(exc))
        return rr

    rr.sold_comps_found = len([c for c in comps if c.status == "sold"])
    if emitter:
        emitter.stage_complete("comps", found=rr.sold_comps_found)

    # Stage C: normalize
    if emitter:
        emitter.stage_start("normalize")
    comps_kept = filter_and_rank(comps, caps)
    rr.comps = comps_kept
    rr.sold_comps_kept = len([c for c in comps_kept if c.status == "sold"])
    if emitter:
        emitter.stage_complete("normalize", kept=rr.sold_comps_kept)

    # Stage D: pricing
    if emitter:
        emitter.stage_start("pricing")
    t_p0 = time.time()
    rr.pricing = compute_pricing(comps_kept)
    rr.timings.price_ms = int((time.time() - t_p0) * 1000)
    if emitter:
        emitter.stage_complete("pricing", median=rr.pricing.median,
                               recommended=rr.pricing.recommended)

    # Stage E: listing (rule-based)
    if emitter:
        emitter.stage_start("listing")
    t_l0 = time.time()
    rr.listing = generate_listing(rr.id_candidates, rr.pricing, comps_summary=[])
    rr.timings.listing_ms = int((time.time() - t_l0) * 1000)
    if emitter:
        emitter.stage_complete("listing")

    rr.timings.total_ms = int((time.time() - t0) * 1000)
    rr.completed_e2e = True

    # Populate cache stats into cost metrics
    try:
        snap = cache.stats.snapshot()
        rr.cost.cache_hits = snap.get("hits", {})
        rr.cost.cache_misses = snap.get("misses", {})
    except Exception:
        pass

    # Validate and set json_valid
    validate_run_result(rr)

    if emitter:
        emitter.run_complete(run_id=run_id)

    return rr
