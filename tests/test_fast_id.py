"""Tests for src/pipeline/fast_id — OpenAI vision item identification."""
import json
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.pipeline.fast_id import _STUB_CANDIDATES


# -- fallback tests ----------------------------------------------------------

@pytest.mark.asyncio
async def test_fallback_missing_openai():
    """When openai is not importable, return stub candidates."""
    # Temporarily remove openai from sys.modules to force ImportError
    saved = sys.modules.get("openai")
    sys.modules["openai"] = None  # type: ignore[assignment]
    try:
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates("/nonexistent/image.jpg")
        assert result == list(_STUB_CANDIDATES)
    finally:
        if saved is not None:
            sys.modules["openai"] = saved
        else:
            sys.modules.pop("openai", None)
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)


@pytest.mark.asyncio
async def test_fallback_missing_file():
    """When the image file doesn't exist, return stub candidates."""
    from src.pipeline.fast_id import fast_id_candidates
    result = await fast_id_candidates("/nonexistent/path/to/image.jpg")
    assert result == list(_STUB_CANDIDATES)


@pytest.mark.asyncio
async def test_fallback_api_error(tmp_path):
    """When the OpenAI call raises, return stub candidates."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg")

    mock_client = AsyncMock()
    mock_client.chat.completions.create.side_effect = RuntimeError("API down")

    mock_openai = MagicMock()
    mock_openai.AsyncOpenAI.return_value = mock_client

    with patch.dict("sys.modules", {"openai": mock_openai}):
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates(str(img))
        importlib.reload(mod)

    assert result == list(_STUB_CANDIDATES)


# -- success tests -----------------------------------------------------------

def _setup_openai_mock(response_content):
    """Create a mock openai module with a preset response."""
    mock_resp = MagicMock()
    mock_resp.choices = [MagicMock()]
    mock_resp.choices[0].message.content = response_content

    mock_client = AsyncMock()
    mock_client.chat.completions.create.return_value = mock_resp

    mock_openai = MagicMock()
    mock_openai.AsyncOpenAI.return_value = mock_client
    return mock_openai


@pytest.mark.asyncio
async def test_success_bare_array(tmp_path):
    """Parse a bare JSON array response correctly."""
    img = tmp_path / "test.png"
    img.write_bytes(b"\x89PNGfake-png")

    candidates = [
        {"name": "Nike Air Max 90", "brand": "Nike", "model": "Air Max 90", "confidence": 0.95},
        {"name": "Running Shoe", "brand": None, "model": None, "confidence": 0.4},
    ]

    mock_openai = _setup_openai_mock(json.dumps(candidates))

    with patch.dict("sys.modules", {"openai": mock_openai}):
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates(str(img))
        importlib.reload(mod)

    assert len(result) == 2
    assert result[0]["name"] == "Nike Air Max 90"
    assert result[0]["confidence"] == 0.95
    assert result[1]["confidence"] == 0.4


@pytest.mark.asyncio
async def test_success_wrapped_response(tmp_path):
    """Parse a wrapped {"candidates": [...]} response correctly."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fake")

    wrapped = {"candidates": [
        {"name": "Vase", "brand": "Pottery Barn", "model": None, "confidence": 0.8},
    ]}

    mock_openai = _setup_openai_mock(json.dumps(wrapped))

    with patch.dict("sys.modules", {"openai": mock_openai}):
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates(str(img))
        importlib.reload(mod)

    assert len(result) == 1
    assert result[0]["name"] == "Vase"
    assert result[0]["brand"] == "Pottery Barn"


@pytest.mark.asyncio
async def test_results_sorted_by_confidence(tmp_path):
    """Results should be sorted by confidence descending."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fake")

    candidates = [
        {"name": "Low", "confidence": 0.1},
        {"name": "High", "confidence": 0.9},
        {"name": "Mid", "confidence": 0.5},
    ]

    mock_openai = _setup_openai_mock(json.dumps(candidates))

    with patch.dict("sys.modules", {"openai": mock_openai}):
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates(str(img))
        importlib.reload(mod)

    assert result[0]["name"] == "High"
    assert result[1]["name"] == "Mid"
    assert result[2]["name"] == "Low"


@pytest.mark.asyncio
async def test_results_capped_at_5(tmp_path):
    """At most 5 candidates returned."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fake")

    candidates = [{"name": f"Item {i}", "confidence": 0.9 - i * 0.05} for i in range(10)]

    mock_openai = _setup_openai_mock(json.dumps(candidates))

    with patch.dict("sys.modules", {"openai": mock_openai}):
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates(str(img))
        importlib.reload(mod)

    assert len(result) == 5


@pytest.mark.asyncio
async def test_success_single_object(tmp_path):
    """Parse a single flat candidate object (no array wrapper)."""
    img = tmp_path / "test.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fake")

    single = {"name": "Nike Air Max 90", "brand": "Nike", "model": "Air Max 90", "confidence": 0.95}

    mock_openai = _setup_openai_mock(json.dumps(single))

    with patch.dict("sys.modules", {"openai": mock_openai}):
        import importlib
        import src.pipeline.fast_id as mod
        importlib.reload(mod)
        result = await mod.fast_id_candidates(str(img))
        importlib.reload(mod)

    assert len(result) == 1
    assert result[0]["name"] == "Nike Air Max 90"
    assert result[0]["confidence"] == 0.95
