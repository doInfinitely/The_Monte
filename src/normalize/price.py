"""Price parsing and normalization for sold-comps records.

Handles scraped price text from eBay, Mercari, and Poshmark,
extracting item price, shipping price, total, and currency.

Example usage (docstring demo):

    >>> from src.normalize.price import parse_price_text, normalize_comps_prices
    >>> p = parse_price_text("$29.99 + $4.99 shipping")
    >>> p.item_price, p.shipping_price, p.total_price
    (29.99, 4.99, 34.98)
    >>> p.currency
    'USD'
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

from src.core.models import CompsRecord


_CURRENCY_SYMBOLS: dict[str, str] = {
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "C$": "CAD",
    "CA$": "CAD",
    "CAD": "CAD",
    "£": "GBP",
    "GBP": "GBP",
    "€": "EUR",
    "EUR": "EUR",
    "¥": "JPY",
    "JPY": "JPY",
    "AU$": "AUD",
    "A$": "AUD",
    "AUD": "AUD",
    "NZ$": "NZD",
    "NZD": "NZD",
    "MX$": "MXN",
    "MXN": "MXN",
}

# Approximate exchange rates to USD (static; good enough for comps pricing).
_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "CAD": 0.74,
    "GBP": 1.27,
    "EUR": 1.09,
    "JPY": 0.0067,
    "AUD": 0.65,
    "NZD": 0.61,
    "MXN": 0.058,
}

# Regex: optional currency prefix, digits with optional commas, optional decimal
_PRICE_RE = re.compile(
    r"(?:(?:US|CA|AU|NZ|MX)?\$|£|€|¥)"
    r"\s*"
    r"(\d{4,}(?:\.\d{1,2})?|\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)"
)

# Bare number fallback (e.g. "29.99" with no symbol)
_BARE_NUM_RE = re.compile(r"(?<!\w)(\d{1,6}(?:\.\d{1,2}))(?!\w)")

_SHIPPING_RE = re.compile(
    r"(?:(?:US|CA|AU|NZ|MX)?\$|£|€|¥)"
    r"\s*"
    r"(\d{4,}(?:\.\d{1,2})?|\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)"
    r"\s*(?:shipping|ship|s/h|s&h|postage|delivery)",
    re.IGNORECASE,
)

_FREE_SHIPPING_RE = re.compile(
    r"free\s+(?:shipping|ship|s/h|s&h|postage|delivery)",
    re.IGNORECASE,
)

_CURRENCY_PREFIX_RE = re.compile(
    r"((?:US|CA|AU|NZ|MX)?\$|£|€|¥|USD|CAD|GBP|EUR|JPY|AUD|NZD|MXN)",
    re.IGNORECASE,
)


@dataclass
class ParsedPrice:
    """Result of parsing a raw price string."""

    item_price: Optional[float] = None
    shipping_price: Optional[float] = None
    total_price: Optional[float] = None
    currency: str = "USD"
    raw: str = ""
    unparseable: bool = False


def _strip_commas(s: str) -> float:
    return float(s.replace(",", ""))


def detect_currency(text: str) -> str:
    """Detect currency from text. Defaults to USD."""
    for prefix in ("US$", "CA$", "AU$", "NZ$", "MX$", "A$", "C$"):
        if prefix in text:
            return _CURRENCY_SYMBOLS[prefix]
    for code in ("CAD", "GBP", "EUR", "JPY", "AUD", "NZD", "MXN", "USD"):
        if code in text.upper():
            return code
    for sym in ("£", "€", "¥", "$"):
        if sym in text:
            return _CURRENCY_SYMBOLS[sym]
    return "USD"


def to_usd(amount: float, currency: str) -> float:
    """Convert amount to USD using static approximate rates."""
    rate = _TO_USD.get(currency, 1.0)
    return round(amount * rate, 2)


def parse_price_text(text: str) -> ParsedPrice:
    """Parse a raw price string into structured price components.

    Handles formats like:
      "$29.99"
      "$29.99 + $4.99 shipping"
      "$100.00 + Free Shipping"
      "£15.00"
      "C$45.00"
      "$1,234.56"
      "29.99" (bare number)
    """
    if not text or not text.strip():
        return ParsedPrice(raw=text or "", unparseable=True)

    text = text.strip()
    result = ParsedPrice(raw=text)
    result.currency = detect_currency(text)

    shipping_match = _SHIPPING_RE.search(text)
    if shipping_match:
        result.shipping_price = _strip_commas(shipping_match.group(1))

    if _FREE_SHIPPING_RE.search(text):
        result.shipping_price = 0.0

    all_prices = _PRICE_RE.findall(text)

    if all_prices:
        amounts = [_strip_commas(p) for p in all_prices]

        if shipping_match and len(amounts) >= 2:
            ship_val = _strip_commas(shipping_match.group(1))
            item_amounts = [a for a in amounts if a != ship_val]
            if item_amounts:
                result.item_price = item_amounts[0]
            elif len(amounts) >= 1:
                result.item_price = amounts[0]
        else:
            result.item_price = amounts[0]
    else:
        bare = _BARE_NUM_RE.findall(text)
        if bare:
            result.item_price = float(bare[0])
        else:
            result.unparseable = True
            return result

    if result.item_price is not None:
        ship = result.shipping_price if result.shipping_price is not None else 0.0
        result.total_price = round(result.item_price + ship, 2)

    return result


def normalize_comp_price(comp: CompsRecord) -> CompsRecord:
    """Fill in price fields on a single CompsRecord using its existing data.

    Parses ``sold_price_evidence_text`` (preferred) or falls back to already-set
    numeric fields. Computes ``total_price`` and ``total_price_usd``.
    """
    price_text = comp.sold_price_evidence_text or ""
    parsed = parse_price_text(price_text)

    if not parsed.unparseable and parsed.item_price is not None:
        if comp.item_price is None:
            comp.item_price = parsed.item_price
        if comp.shipping_price is None and parsed.shipping_price is not None:
            comp.shipping_price = parsed.shipping_price
        if parsed.currency and parsed.currency != "USD":
            comp.currency = parsed.currency
        elif comp.currency == "USD" and parsed.currency:
            comp.currency = parsed.currency

    if comp.item_price is not None and comp.total_price is None:
        ship = comp.shipping_price if comp.shipping_price is not None else 0.0
        comp.total_price = round(comp.item_price + ship, 2)

    if comp.total_price is not None and comp.total_price_usd is None:
        comp.total_price_usd = to_usd(comp.total_price, comp.currency)

    return comp


def normalize_comps_prices(comps: List[CompsRecord]) -> List[CompsRecord]:
    """Fill in price fields for a list of CompsRecord objects in-place.

    Returns the same list (mutated) for convenience chaining.
    """
    for comp in comps:
        normalize_comp_price(comp)
    return comps
