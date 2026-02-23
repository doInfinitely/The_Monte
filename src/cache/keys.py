"""Cache key construction.

Three namespaces, each prefixed for easy identification:

- ``img2id``   — image hash → product ID candidates
- ``q2comps``  — (source, query) → scraped comparable listings
- ``url2parsed`` — (source, url) → parsed listing detail

Keys are designed to be human-readable for debugging while staying
collision-free via SHA-256 truncation of variable-length inputs.
"""

from __future__ import annotations

import hashlib

NAMESPACES = ("img2id", "q2comps", "url2parsed")
DEFAULT_VERSION = "v1"


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:32]


def key_image_to_id(image_hash: str, version: str = DEFAULT_VERSION) -> str:
    """Cache key for image → ID mapping."""
    return f"img2id:{version}:{image_hash}"


def key_query_to_comps(
    source: str, query: str, version: str = DEFAULT_VERSION
) -> str:
    """Cache key for query → sold comps list."""
    return f"q2comps:{source}:{version}:{_sha(query)}"


def key_url_to_parsed(
    source: str, url: str, version: str = DEFAULT_VERSION
) -> str:
    """Cache key for URL → parsed listing detail."""
    return f"url2parsed:{source}:{version}:{_sha(url)}"


def namespace_of(key: str) -> str:
    """Extract the namespace prefix from a fully-formed key."""
    return key.split(":", 1)[0] if ":" in key else "_default"
