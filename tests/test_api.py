"""Tests for src/api/app — FastAPI endpoints."""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from src.core.models import RunResult, CapsConfig, PricingSummary, ListingJSON, StageTimings


def _mock_run_result() -> RunResult:
    """Build a complete RunResult for mocking."""
    return RunResult(
        run_id="test-123",
        completed_e2e=True,
        json_valid=True,
        sold_comps_found=5,
        sold_comps_kept=3,
        timings=StageTimings(id_ms=100, price_ms=50, listing_ms=200, total_ms=500),
        pricing=PricingSummary(median=50.0, recommended=55.0, confidence=0.7, confidence_label="medium"),
        listing=ListingJSON(
            title="Test Item",
            description="A test listing.",
            tags=["tag" + str(i) for i in range(13)],
            materials=["wood"],
            flaws=["minor scratch"],
        ),
    )


def test_health():
    """GET /health returns ok."""
    from fastapi.testclient import TestClient
    from src.api.app import app

    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_run_sse_returns_event_source():
    """GET /run_sse returns an SSE event stream."""
    from fastapi.testclient import TestClient
    from src.api.app import app

    rr = _mock_run_result()

    with patch("src.api.app.run_flow", new_callable=AsyncMock, return_value=rr):
        client = TestClient(app)
        resp = client.get("/run_sse?image_path=/tmp/test.jpg")

    assert resp.status_code == 200
    # SSE responses have text/event-stream content type
    assert "text/event-stream" in resp.headers.get("content-type", "")


def test_run_sse_with_system_prompt():
    """GET /run_sse with system_prompt uses run_flow_with_prompt."""
    from fastapi.testclient import TestClient
    from src.api.app import app

    rr = _mock_run_result()

    with patch("src.api.app.run_flow_with_prompt", new_callable=AsyncMock, return_value=rr) as mock_fn:
        client = TestClient(app)
        resp = client.get("/run_sse?image_path=/tmp/test.jpg&system_prompt=Generate+listing")

    assert resp.status_code == 200
    mock_fn.assert_called_once()
