"""Base scraper protocol and shared helpers for marketplace scrapers."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Protocol, Sequence

from ..core.models import CompsRecord

log = logging.getLogger(__name__)

# Known placeholder / 1x1 tracking pixel patterns
_PLACEHOLDER_PATTERNS = (
    re.compile(r"/gif/s\.gif", re.IGNORECASE),
    re.compile(r"data:image/"),
    re.compile(r"placeholder", re.IGNORECASE),
    re.compile(r"/static/.*default", re.IGNORECASE),
    re.compile(r"1x1", re.IGNORECASE),
    re.compile(r"/no[-_]?image", re.IGNORECASE),
)

# Common CAPTCHA page indicators
_CAPTCHA_SIGNALS = (
    "captcha",
    "verify you are human",
    "are you a robot",
    "unusual traffic",
    "blocked",
    "access denied",
    "please verify",
    "challenge-running",
    "cf-challenge",
    "recaptcha",
    "hcaptcha",
)


class ScraperProtocol(Protocol):
    """Protocol that all marketplace scrapers must satisfy."""

    async def search_sold(
        self,
        query: str,
        caps: Dict[str, int],
        cache: Any,
        browser: Any,
    ) -> List[CompsRecord]: ...


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


async def query_first(parent: Any, selectors: Sequence[str]) -> Optional[Any]:
    """Try *selectors* in order, return the first element found (or None).

    Logs a warning when the primary (first) selector misses but a later one
    hits — this signals that a marketplace changed its DOM.
    """
    for i, sel in enumerate(selectors):
        el = await parent.query_selector(sel)
        if el is not None:
            if i > 0:
                log.warning(
                    "Primary selector %r missed; fallback %r matched — "
                    "DOM may have changed",
                    selectors[0],
                    sel,
                )
            return el
    return None


async def query_first_all(
    parent: Any, selectors: Sequence[str], *, min_results: int = 1
) -> List[Any]:
    """Try *selectors* in order, return the first list with >= *min_results*.

    Returns an empty list if no selector produced enough results.
    """
    for i, sel in enumerate(selectors):
        els = await parent.query_selector_all(sel)
        if len(els) >= min_results:
            if i > 0:
                log.warning(
                    "Primary selector %r matched < %d; fallback %r used — "
                    "DOM may have changed",
                    selectors[0],
                    min_results,
                    sel,
                )
            return els
    return []


def is_placeholder_image(url: str) -> bool:
    """Return True if *url* looks like a placeholder or tracking pixel."""
    if not url:
        return True
    for pat in _PLACEHOLDER_PATTERNS:
        if pat.search(url):
            return True
    return False


async def detect_captcha(page: Any) -> bool:
    """Heuristic check for CAPTCHA / bot-block pages.

    Inspects the page title and a snippet of body text for known signals.
    Returns True if the page is likely a CAPTCHA challenge.
    """
    try:
        title = await page.title()
        body_text = await page.evaluate(
            "() => (document.body && document.body.innerText || '').slice(0, 2000)"
        )
        combined = (title + " " + body_text).lower()
        for signal in _CAPTCHA_SIGNALS:
            if signal in combined:
                log.warning("CAPTCHA / bot-block detected (signal=%r)", signal)
                return True
    except Exception:
        log.debug("CAPTCHA detection failed", exc_info=True)
    return False
