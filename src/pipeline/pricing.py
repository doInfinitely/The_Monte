from __future__ import annotations

from statistics import median, quantiles
from typing import List, Tuple

from ..core.models import CompsRecord, ConfidenceLabel, PricingSummary

_MIN_EVIDENCE_COUNT = 5
_FENCE_K = 1.5
_ABSOLUTE_FLOOR_USD = 0.50
_ABSOLUTE_CEILING_USD = 50_000.0

_W_COUNT = 0.45
_W_SPREAD = 0.35
_W_PROOF = 0.20


def _extract_prices(comps: List[CompsRecord]) -> List[float]:
    """Pull positive USD prices, preferring total_price_usd."""
    prices: List[float] = []
    for c in comps:
        p = c.total_price_usd if c.total_price_usd is not None else c.total_price
        if p is not None and p > 0:
            prices.append(float(p))
    return prices


def _quartiles(prices: List[float]) -> Tuple[float, float, float]:
    """Return (Q1, median, Q3) via inclusive interpolation."""
    q1, q2, q3 = quantiles(prices, n=4, method="inclusive")
    return q1, q2, q3


def _count_confidence(n: int) -> float:
    if n == 0:
        return 0.0
    if n <= 2:
        return 0.15
    if n <= 4:
        return 0.35
    if n <= 9:
        return 0.60
    if n <= 14:
        return 0.80
    return 1.0


def _spread_confidence(iqr: float, med: float) -> float:
    """Tighter IQR-to-median ratio → higher confidence."""
    if med <= 0:
        return 0.0
    cv = iqr / med
    if cv < 0.10:
        return 1.0
    if cv < 0.25:
        return 0.85
    if cv < 0.50:
        return 0.65
    if cv < 0.80:
        return 0.40
    return 0.20


def _proof_confidence(comps: List[CompsRecord]) -> float:
    vals = [c.proof_confidence for c in comps if c.proof_confidence > 0]
    return sum(vals) / len(vals) if vals else 0.0


def _confidence_label(score: float) -> ConfidenceLabel:
    if score >= 0.70:
        return "high"
    if score >= 0.40:
        return "medium"
    return "low"


def _sanity_clamp(
    recommended: float, q1: float, q3: float, iqr: float
) -> Tuple[float, bool]:
    """Clamp to Tukey fences intersected with absolute bounds."""
    lower = max(q1 - _FENCE_K * iqr, _ABSOLUTE_FLOOR_USD)
    upper = min(q3 + _FENCE_K * iqr, _ABSOLUTE_CEILING_USD)
    clamped = max(lower, min(recommended, upper))
    was_clamped = abs(clamped - recommended) > 1e-9
    return round(clamped, 2), was_clamped


def compute_pricing(comps_kept: List[CompsRecord]) -> PricingSummary:
    """Compute pricing stats from filtered/ranked comps.

    Returns median, IQR, recommended price, confidence score with
    label, low-evidence flag, and sanity-clamp status.

    Example::

        >>> from datetime import datetime, timezone
        >>> now = datetime.now(timezone.utc).isoformat()
        >>> comps = [CompsRecord(source='ebay', listing_id=str(i), url='u',
        ...          scraped_at=now, total_price_usd=p)
        ...          for i, p in enumerate([10, 12, 14, 15, 18])]
        >>> ps = compute_pricing(comps)
        >>> ps.confidence_label
        'medium'
    """
    prices = _extract_prices(comps_kept)
    n = len(prices)

    if n == 0:
        return PricingSummary()

    # Sparse: can't compute meaningful IQR with < 3 prices
    if n < 3:
        med = median(prices)
        conf = round(
            _count_confidence(n) * 0.5 + _proof_confidence(comps_kept) * 0.5, 2
        )
        rec = max(_ABSOLUTE_FLOOR_USD, min(med, _ABSOLUTE_CEILING_USD))
        clamped = abs(rec - med) > 1e-9
        return PricingSummary(
            median=round(med, 2),
            iqr=None,
            recommended=round(rec, 2),
            confidence=conf,
            confidence_label=_confidence_label(conf),
            low_evidence=True,
            sanity_clamped=clamped,
        )

    q1, med, q3 = _quartiles(prices)
    iqr = q3 - q1

    for c in comps_kept:
        p = c.total_price_usd if c.total_price_usd is not None else c.total_price
        if p is not None and p > 0:
            c.included_in_stats = True

    recommended, was_clamped = _sanity_clamp(med, q1, q3, iqr)

    conf = round(
        _W_COUNT * _count_confidence(n)
        + _W_SPREAD * _spread_confidence(iqr, med)
        + _W_PROOF * _proof_confidence(comps_kept),
        2,
    )

    return PricingSummary(
        median=round(med, 2),
        iqr=round(iqr, 2),
        recommended=round(recommended, 2),
        confidence=conf,
        confidence_label=_confidence_label(conf),
        low_evidence=n < _MIN_EVIDENCE_COUNT,
        sanity_clamped=was_clamped,
    )
