from datetime import datetime, timezone
from src.pipeline.pricing import compute_pricing
from src.core.models import CompsRecord


def _comp(price: float) -> CompsRecord:
    now = datetime.now(timezone.utc).isoformat()
    return CompsRecord(source='ebay', listing_id=str(price), url='u', status='sold', scraped_at=now, total_price=price, total_price_usd=price)


def test_pricing_sparse_low():
    ps = compute_pricing([_comp(10), _comp(12)])
    assert ps.low_evidence is True
