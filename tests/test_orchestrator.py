import pytest
from src.pipeline.orchestrator import run_flow


@pytest.mark.asyncio
async def test_orchestrator_runs(tmp_path):
    rr = await run_flow(str(tmp_path / 'img.jpg'))
    assert rr.completed_e2e is True
    assert rr.listing is not None
