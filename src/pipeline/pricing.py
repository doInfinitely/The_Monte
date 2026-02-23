from __future__ import annotations

from typing import List
from statistics import median
from ..core.models import CompsRecord, PricingSummary


def compute_pricing(comps_kept: List[CompsRecord]) -> PricingSummary:
    prices = [c.total_price_usd or c.total_price for c in comps_kept if (c.total_price_usd or c.total_price)]
    if len(prices) < 3:
        return PricingSummary(
            median=median(prices) if prices else None,
            iqr=None,
            recommended=median(prices) if prices else None,
            confidence=0.2,
            confidence_label="low",
            low_evidence=True,
        )
    prices_sorted = sorted(prices)
    q25 = prices_sorted[int(0.25 * (len(prices_sorted) - 1))]
    q75 = prices_sorted[int(0.75 * (len(prices_sorted) - 1))]
    m = median(prices_sorted)
    iqr = q75 - q25
    return PricingSummary(
        median=m,
        iqr=iqr,
        recommended=m,
        confidence=0.6,
        confidence_label="medium",
        low_evidence=False,
        sanity_clamped=False,
    )
