"""Tests for src/scrapers/aggregator — parallel fanout, cap enforcement,
interleaving, stagger delay, and retry logic."""
from __future__ import annotations

import asyncio
import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from src.core.models import CompsRecord
from src.scrapers.aggregator import aggregate_comps, _run_scraper


# -- helpers ------------------------------------------------------------------

def _comp(source: str, idx: int) -> CompsRecord:
    """Build a single mock CompsRecord."""
    now = datetime.now(timezone.utc).isoformat()
    return CompsRecord(
        source=source,
        listing_id=f"{source}-{idx}",
        url=f"https://{source}.com/item/{idx}",
        status="sold",
        scraped_at=now,
        title=f"{source} item {idx}",
        total_price=50.0 + idx * 10,
        total_price_usd=50.0 + idx * 10,
        item_price=50.0 + idx * 10,
        proof_confidence=0.8,
    )


def _scraper(name: str, comps: list[CompsRecord]):
    """Build a scraper dict that returns given comps."""
    fn = AsyncMock(return_value=comps)
    return {"name": name, "fn": fn}


def _failing_scraper(name: str, exc: Exception | None = None):
    """Build a scraper dict that raises an exception."""
    fn = AsyncMock(side_effect=exc or RuntimeError(f"{name} crashed"))
    return {"name": name, "fn": fn}


# -- _run_scraper isolation ---------------------------------------------------

@pytest.mark.asyncio
async def test_run_scraper_returns_results():
    """_run_scraper returns results from a successful scraper."""
    comps = [_comp("ebay", 0)]
    fn = AsyncMock(return_value=comps)
    result = await _run_scraper("ebay", fn, "test", {}, None, None)
    assert result == comps


@pytest.mark.asyncio
async def test_run_scraper_catches_exception():
    """_run_scraper returns [] when scraper raises."""
    fn = AsyncMock(side_effect=RuntimeError("boom"))
    result = await _run_scraper("ebay", fn, "test", {}, None, None)
    assert result == []


@pytest.mark.asyncio
async def test_run_scraper_retries_on_failure():
    """_run_scraper retries the configured number of times."""
    fn = AsyncMock(side_effect=[RuntimeError("boom"), [_comp("ebay", 0)]])
    result = await _run_scraper("ebay", fn, "test", {}, None, None, max_retries=1)
    assert len(result) == 1
    assert fn.await_count == 2


@pytest.mark.asyncio
async def test_run_scraper_exhausts_retries():
    """_run_scraper returns [] after exhausting retries."""
    fn = AsyncMock(side_effect=RuntimeError("persistent"))
    result = await _run_scraper("ebay", fn, "test", {}, None, None, max_retries=1)
    assert result == []
    assert fn.await_count == 2


# -- aggregate_comps ----------------------------------------------------------

@pytest.mark.asyncio
async def test_parallel_fanout():
    """All scrapers are called in parallel mode."""
    s1 = _scraper("ebay", [_comp("ebay", 0)])
    s2 = _scraper("mercari", [_comp("mercari", 0)])
    s3 = _scraper("poshmark", [_comp("poshmark", 0)])

    result = await aggregate_comps(
        "test query", {"max_text_comps_fetched": 40},
        cache=None, browser=None, scrapers=[s1, s2, s3],
        stagger_ms=0,
    )
    assert len(result) == 3
    s1["fn"].assert_awaited_once()
    s2["fn"].assert_awaited_once()
    s3["fn"].assert_awaited_once()


@pytest.mark.asyncio
async def test_sequential_mode():
    """Sequential mode calls scrapers one at a time."""
    s1 = _scraper("ebay", [_comp("ebay", 0)])
    s2 = _scraper("mercari", [_comp("mercari", 0)])

    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 40},
        cache=None, browser=None, scrapers=[s1, s2], parallel=False,
    )
    assert len(result) == 2
    s1["fn"].assert_awaited_once()
    s2["fn"].assert_awaited_once()


@pytest.mark.asyncio
async def test_cap_enforcement():
    """Global cap limits total results across all sources."""
    s1 = _scraper("ebay", [_comp("ebay", i) for i in range(20)])
    s2 = _scraper("mercari", [_comp("mercari", i) for i in range(20)])

    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 5},
        cache=None, browser=None, scrapers=[s1, s2], stagger_ms=0,
    )
    assert len(result) == 5


@pytest.mark.asyncio
async def test_interleaving():
    """Results are interleaved across sources (round-robin)."""
    s1 = _scraper("ebay", [_comp("ebay", i) for i in range(3)])
    s2 = _scraper("mercari", [_comp("mercari", i) for i in range(3)])

    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 6},
        cache=None, browser=None, scrapers=[s1, s2], stagger_ms=0,
    )
    # Interleaved: ebay-0, mercari-0, ebay-1, mercari-1, ...
    sources = [c.source for c in result]
    assert sources == ["ebay", "mercari", "ebay", "mercari", "ebay", "mercari"]


@pytest.mark.asyncio
async def test_interleaving_uneven_sources():
    """Interleaving handles sources with different result counts."""
    s1 = _scraper("ebay", [_comp("ebay", i) for i in range(5)])
    s2 = _scraper("mercari", [_comp("mercari", 0)])

    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 10},
        cache=None, browser=None, scrapers=[s1, s2], stagger_ms=0,
    )
    assert len(result) == 6
    # First round: ebay-0, mercari-0; then mercari exhausted, remaining: ebay-1..4
    assert result[0].source == "ebay"
    assert result[1].source == "mercari"
    assert all(c.source == "ebay" for c in result[2:])


@pytest.mark.asyncio
async def test_partial_failure():
    """If one scraper fails, others' results are still returned."""
    s1 = _scraper("ebay", [_comp("ebay", i) for i in range(3)])
    s2 = _failing_scraper("mercari")
    s3 = _scraper("poshmark", [_comp("poshmark", i) for i in range(2)])

    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 40},
        cache=None, browser=None, scrapers=[s1, s2, s3],
        stagger_ms=0, max_retries=0,
    )
    assert len(result) == 5
    sources = {c.source for c in result}
    assert "ebay" in sources
    assert "poshmark" in sources


@pytest.mark.asyncio
async def test_all_scrapers_fail():
    """If all scrapers fail, return empty list."""
    s1 = _failing_scraper("ebay")
    s2 = _failing_scraper("mercari")

    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 40},
        cache=None, browser=None, scrapers=[s1, s2],
        stagger_ms=0, max_retries=0,
    )
    assert result == []


@pytest.mark.asyncio
async def test_empty_scrapers_list():
    """Empty scraper list returns empty results."""
    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 40},
        cache=None, browser=None, scrapers=[],
    )
    assert result == []


@pytest.mark.asyncio
async def test_default_cap_is_40():
    """If max_text_comps_fetched not in caps, defaults to 40."""
    big = [_comp("ebay", i) for i in range(50)]
    s1 = _scraper("ebay", big)

    result = await aggregate_comps(
        "test", {},  # no cap key
        cache=None, browser=None, scrapers=[s1], stagger_ms=0,
    )
    assert len(result) == 40


@pytest.mark.asyncio
async def test_cache_and_browser_forwarded():
    """Cache and browser are forwarded to each scraper function."""
    cache_mock = MagicMock()
    browser_mock = MagicMock()
    # Remove new_tab so aggregator falls back to passing browser directly
    del browser_mock.new_tab
    s1 = _scraper("ebay", [])

    await aggregate_comps(
        "my query", {"max_text_comps_fetched": 10},
        cache=cache_mock, browser=browser_mock, scrapers=[s1],
        stagger_ms=0,
    )

    call_kwargs = s1["fn"].call_args
    assert call_kwargs[1]["cache"] is cache_mock
    assert call_kwargs[1]["browser"] is browser_mock
    assert call_kwargs[0][0] == "my query"


@pytest.mark.asyncio
async def test_stagger_delay_applied():
    """Stagger delay spaces out scraper launches."""
    timestamps: list[float] = []
    loop = asyncio.get_event_loop()

    async def _track_time(*args, **kwargs):
        timestamps.append(loop.time())
        return []

    s1 = {"name": "a", "fn": _track_time}
    s2 = {"name": "b", "fn": _track_time}

    await aggregate_comps(
        "test", {"max_text_comps_fetched": 10},
        cache=None, browser=None, scrapers=[s1, s2],
        stagger_ms=100,
    )

    assert len(timestamps) == 2
    # Second scraper should be launched ~100ms after the first
    delta = timestamps[1] - timestamps[0]
    assert delta >= 0.05  # allow some tolerance


@pytest.mark.asyncio
async def test_retry_recovers_from_failure():
    """Aggregator retries a failing scraper and recovers."""
    call_count = 0
    async def _flaky(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("transient")
        return [_comp("ebay", 0)]

    s1 = {"name": "ebay", "fn": _flaky}
    result = await aggregate_comps(
        "test", {"max_text_comps_fetched": 10},
        cache=None, browser=None, scrapers=[s1],
        stagger_ms=0, max_retries=1,
    )
    assert len(result) == 1
    assert call_count == 2
