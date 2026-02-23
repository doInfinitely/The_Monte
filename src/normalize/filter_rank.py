from __future__ import annotations

from typing import List
from ..core.models import CompsRecord, CapsConfig


def filter_and_rank(comps: List[CompsRecord], caps: CapsConfig) -> List[CompsRecord]:
    # TODO: bundle detection, dedupe, scoring
    sold = [c for c in comps if c.status == "sold"]
    for c in sold:
        c.included_in_stats = True
    return sold[: caps.max_comps_kept]
