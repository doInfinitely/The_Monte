import pytest
from src.scrapers import poshmark


@pytest.mark.asyncio
async def test_poshmark_stub():
    comps = await poshmark.search_sold('test', {'max_text_comps_fetched': 10}, cache=None, browser=None)
    assert len(comps) >= 1
    assert comps[0].source == 'poshmark'
