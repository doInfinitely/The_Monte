from datetime import datetime, timezone
from src.normalize.filter_rank import filter_and_rank
from src.core.models import CompsRecord, CapsConfig


def test_filter_rank_caps():
    now = datetime.now(timezone.utc).isoformat()
    comps = [CompsRecord(source='ebay', listing_id=str(i), url='u', status='sold', scraped_at=now, total_price=1.0) for i in range(50)]
    kept = filter_and_rank(comps, CapsConfig(max_comps_kept=7))
    assert len(kept) == 7
