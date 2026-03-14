"""Multi-source scraper aggregator with parallel fanout and cap enforcement."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Coroutine, Dict, List, Optional

from ..core.models import CompsRecord
from . import ebay, mercari, poshmark

log = logging.getLogger(__name__)

# Type alias for a scraper search function
SearchFn = Callable[..., Coroutine[Any, Any, List[CompsRecord]]]

# Default scraper registry
DEFAULT_SCRAPERS: List[Dict[str, Any]] = [
    {"name": "ebay", "fn": ebay.search_sold},
    {"name": "mercari", "fn": mercari.search_sold},
    {"name": "poshmark", "fn": poshmark.search_sold},
]


async def _run_scraper(
    name: str,
    fn: SearchFn,
    query: str,
    caps: Dict[str, int],
    cache: Any,
    browser: Any,
) -> List[CompsRecord]:
    """Run a single scraper with error isolation."""
    try:
        return await fn(query, caps, cache=cache, browser=browser)
    except Exception:
        log.exception("Scraper %s failed for query: %s", name, query)
        return []


async def _run_scraper_in_tab(
    name: str,
    fn: SearchFn,
    query: str,
    caps: Dict[str, int],
    cache: Any,
    browser: Any,
) -> List[CompsRecord]:
    """Run a single scraper in its own browser tab for isolation."""
    try:
        async with browser.new_tab() as tab:
            return await fn(query, caps, cache=cache, browser=tab)
    except Exception:
        log.exception("Scraper %s failed for query: %s", name, query)
        return []


async def aggregate_comps(
    query: str,
    caps: Dict[str, int],
    cache: Any,
    browser: Any,
    *,
    scrapers: Optional[List[Dict[str, Any]]] = None,
    parallel: bool = True,
) -> List[CompsRecord]:
    """Fan out to multiple scrapers and aggregate results.

    Parameters
    ----------
    query : str
        Search query to pass to each scraper.
    caps : dict
        Caps config dict (must include ``max_text_comps_fetched``).
    cache : any
        Cache instance (or None).
    browser : any
        Browser session for page scraping.
    scrapers : list, optional
        List of ``{"name": str, "fn": SearchFn}`` dicts. Defaults to
        ebay + mercari + poshmark.
    parallel : bool
        If True (default), run scrapers concurrently via asyncio.gather.
        If False, run sequentially (useful for debugging).

    Returns
    -------
    List[CompsRecord]
        Aggregated results from all scrapers, capped at
        ``caps["max_text_comps_fetched"]``.

    Notes
    -----
    - Partial failures are tolerated: if one scraper fails, results from
      the others are still returned.
    - The global cap ``max_text_comps_fetched`` is enforced across all
      sources combined. Individual scrapers also respect the cap internally.
    - When running in parallel, each scraper gets its own browser tab to
      prevent concurrent navigations from aborting each other.
    """
    scrapers = scrapers or DEFAULT_SCRAPERS
    max_total = caps.get("max_text_comps_fetched", 40)

    has_tabs = hasattr(browser, "new_tab")

    if parallel:
        if has_tabs:
            tasks = [
                _run_scraper_in_tab(s["name"], s["fn"], query, caps, cache, browser)
                for s in scrapers
            ]
        else:
            tasks = [
                _run_scraper(s["name"], s["fn"], query, caps, cache, browser)
                for s in scrapers
            ]
        results_per_source = await asyncio.gather(*tasks)
    else:
        results_per_source = []
        for s in scrapers:
            result = await _run_scraper(s["name"], s["fn"], query, caps, cache, browser)
            results_per_source.append(result)

    # Interleave results from sources for fair distribution under cap
    all_comps: List[CompsRecord] = []
    source_iters = [iter(comps) for comps in results_per_source]

    while source_iters and len(all_comps) < max_total:
        exhausted = []
        for i, it in enumerate(source_iters):
            if len(all_comps) >= max_total:
                break
            try:
                all_comps.append(next(it))
            except StopIteration:
                exhausted.append(i)
        # Remove exhausted iterators in reverse order
        for i in reversed(exhausted):
            source_iters.pop(i)

    return all_comps[:max_total]
