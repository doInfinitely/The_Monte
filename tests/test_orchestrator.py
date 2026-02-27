"""Tests for src/pipeline/orchestrator — full pipeline with mock browser/scrapers."""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone

from src.core.models import RunResult, CapsConfig, CompsRecord
from src.pipeline.stream import StreamEmitter


# -- helpers -------------------------------------------------------------------

def _mock_comps(n: int = 9) -> list[CompsRecord]:
    """Build mock CompsRecords for testing (mix of sources)."""
    sources = ["ebay", "mercari", "poshmark"]
    now = datetime.now(timezone.utc).isoformat()
    return [
        CompsRecord(
            source=sources[i % 3],
            listing_id=f"{sources[i % 3]}-{i}",
            url=f"https://{sources[i % 3]}.com/item/{i}",
            status="sold",
            scraped_at=now,
            title=f"Test item {i}",
            total_price=50.0 + i * 10,
            total_price_usd=50.0 + i * 10,
            item_price=50.0 + i * 10,
            proof_confidence=0.8,
        )
        for i in range(n)
    ]


def _patch_browser():
    """Patch PlaywrightBrowserSession to avoid real browser launch."""
    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)
    mock_session.page = AsyncMock()

    return patch(
        "src.pipeline.orchestrator.PlaywrightBrowserSession",
        return_value=mock_session,
    ), mock_session


def _patch_aggregator(comps=None):
    """Patch aggregate_comps to return mock comps."""
    return patch(
        "src.pipeline.orchestrator.aggregate_comps",
        new_callable=AsyncMock,
        return_value=comps if comps is not None else _mock_comps(),
    )


# -- basic flow tests ---------------------------------------------------------

@pytest.mark.asyncio
async def test_run_flow_completes(tmp_path):
    """run_flow completes e2e with mock browser and aggregator."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator()
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), cache=cache_mock)

    assert rr.completed_e2e is True
    assert rr.listing is not None
    assert rr.pricing is not None
    assert rr.timings.total_ms >= 0


@pytest.mark.asyncio
async def test_run_flow_with_prompt_completes(tmp_path):
    """run_flow_with_prompt completes e2e with mock browser and aggregator."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator()
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow_with_prompt
        rr = await run_flow_with_prompt(str(img), "Generate a listing", cache=cache_mock)

    assert rr.completed_e2e is True
    assert rr.listing is not None


# -- cache wiring --------------------------------------------------------------

@pytest.mark.asyncio
async def test_cache_passed_to_aggregator(tmp_path):
    """Cache instance is passed through to aggregate_comps."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_mock = AsyncMock(return_value=[])
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with browser_patch, patch("src.pipeline.orchestrator.aggregate_comps", agg_mock):
        from src.pipeline.orchestrator import run_flow
        await run_flow(str(img), cache=cache_mock)

    assert agg_mock.call_count == 1
    _, kwargs = agg_mock.call_args
    assert kwargs.get("cache") is cache_mock


@pytest.mark.asyncio
async def test_cache_stats_populated(tmp_path):
    """Cache stats are written into RunResult.cost."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator()
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {
        "hits": {"q2comps": 2},
        "misses": {"q2comps": 1},
    }

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), cache=cache_mock)

    assert rr.cost.cache_hits == {"q2comps": 2}
    assert rr.cost.cache_misses == {"q2comps": 1}


# -- SSE emitter integration --------------------------------------------------

@pytest.mark.asyncio
async def test_emitter_receives_events(tmp_path):
    """StreamEmitter receives stage events during pipeline execution."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator()
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}
    emitter = StreamEmitter()

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), emitter=emitter, cache=cache_mock)

    events = emitter.events
    event_types = [e.event.value for e in events]

    assert "RUN_START" in event_types
    assert "RUN_COMPLETE" in event_types
    assert event_types.count("STAGE_START") >= 4  # id, comps, normalize, pricing, listing
    assert event_types.count("STAGE_COMPLETE") >= 4


@pytest.mark.asyncio
async def test_emitter_none_is_fine(tmp_path):
    """Pipeline works without an emitter (optional)."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator()
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), cache=cache_mock)

    assert rr.completed_e2e is True


# -- validation ----------------------------------------------------------------

@pytest.mark.asyncio
async def test_json_valid_set_by_validation(tmp_path):
    """json_valid is set by validate_run_result, not hardcoded."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator()
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), cache=cache_mock)

    assert rr.json_valid is True
    assert rr.listing is not None
    assert len(rr.listing.tags) == 13


# -- error handling ------------------------------------------------------------

@pytest.mark.asyncio
async def test_browser_session_error_returns_partial_result(tmp_path):
    """If the browser session crashes, return partial result with error info."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(side_effect=RuntimeError("Browser launch failed"))
    mock_session.__aexit__ = AsyncMock(return_value=False)

    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with patch("src.pipeline.orchestrator.PlaywrightBrowserSession", return_value=mock_session):
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), cache=cache_mock)

    assert rr.completed_e2e is False
    assert rr.error_stage == "comps"
    assert rr.error_code == "scraper_timeout"


@pytest.mark.asyncio
async def test_emitter_captures_error_events(tmp_path):
    """Emitter captures error events when browser session fails."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(side_effect=RuntimeError("Crash"))
    mock_session.__aexit__ = AsyncMock(return_value=False)

    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}
    emitter = StreamEmitter()

    with patch("src.pipeline.orchestrator.PlaywrightBrowserSession", return_value=mock_session):
        from src.pipeline.orchestrator import run_flow
        await run_flow(str(img), emitter=emitter, cache=cache_mock)

    event_types = [e.event.value for e in emitter.events]
    assert "STAGE_ERROR" in event_types
    assert "RUN_ERROR" in event_types


# -- comps count / caps --------------------------------------------------------

@pytest.mark.asyncio
async def test_sold_comps_counted(tmp_path):
    """sold_comps_found and sold_comps_kept are set correctly."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8fake")

    browser_patch, _ = _patch_browser()
    agg_patch = _patch_aggregator(comps=_mock_comps(10))
    cache_mock = MagicMock()
    cache_mock.stats.snapshot.return_value = {"hits": {}, "misses": {}}

    with browser_patch, agg_patch:
        from src.pipeline.orchestrator import run_flow
        rr = await run_flow(str(img), cache=cache_mock)

    assert rr.sold_comps_found == 10
    assert rr.sold_comps_kept <= rr.sold_comps_found
