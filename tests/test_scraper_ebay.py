import pytest
from src.scrapers import ebay


@pytest.mark.asyncio
async def test_ebay_stub():
    comps = await ebay.search_sold('test', {'max_text_comps_fetched': 10}, cache=None, browser=None)
    assert len(comps) >= 1
    assert comps[0].source == 'ebay'
