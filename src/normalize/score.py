"""Deterministic relevance and match scoring for sold-comps records.

Scoring pipeline:
  1. text_relevance_score  — token-overlap similarity between query and comp title
  2. final_match_score     — weighted blend of text relevance, image similarity,
                             proof confidence, and sold-status bonus

All scores are floats in [0.0, 1.0].

Example usage (docstring demo):
    >>> from src.core.models import CompsRecord
    >>> comp = CompsRecord(
    ...     source="ebay", listing_id="1", url="https://ebay.com/1",
    ...     scraped_at="2025-01-01T00:00:00Z",
    ...     title="Sony WH-1000XM4 Wireless Headphones Black",
    ...     status="sold", proof_confidence=0.9,
    ... )
    >>> score = compute_text_relevance("sony wh-1000xm4 headphones", comp.title)
    >>> 0.0 <= score <= 1.0
    True
"""

from __future__ import annotations

import re
import string
from typing import List, Optional

from ..core.models import CompsRecord

_STOPWORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "is", "it", "as", "be", "was", "are",
        "this", "that", "new", "pre", "owned", "used", "lot", "set",
    }
)

_SPLIT_RE = re.compile(r"[\s/\-_,.:;!?()]+")
_PUNCT_TABLE = str.maketrans("", "", "".join(c for c in string.punctuation if c not in "-/"))


def _tokenize(text: str) -> List[str]:
    """Lowercase, split on whitespace and common delimiters, remove stopwords."""
    tokens = _SPLIT_RE.split(text.lower())
    return [
        t for t in (tok.translate(_PUNCT_TABLE) for tok in tokens)
        if t and t not in _STOPWORDS
    ]


def compute_text_relevance(query: str, title: str) -> float:
    """Compute token-overlap relevance between a search query and a comp title.

    Uses a weighted Jaccard-like metric: tokens that appear in both query and
    title count as matches.  The score is (matched / query_token_count) so a
    perfect match on the query side yields 1.0 even if the title has extras.

    Returns 0.0 when query is empty or there are no overlapping tokens.
    """
    q_tokens = _tokenize(query)
    if not q_tokens:
        return 0.0

    t_tokens_set = set(_tokenize(title))
    if not t_tokens_set:
        return 0.0

    hits = sum(1 for qt in q_tokens if qt in t_tokens_set)
    return round(hits / len(q_tokens), 4)


_W_TEXT = 0.50
_W_IMAGE = 0.25
_W_PROOF = 0.15
_W_SOLD = 0.10


def compute_final_score(
    text_relevance: float,
    image_similarity: Optional[float] = None,
    proof_confidence: float = 0.0,
    is_sold: bool = False,
) -> float:
    """Combine relevance signals into a single [0, 1] final match score.

    Weights:
        text_relevance    50 %
        image_similarity  25 %  (redistributed to text if unavailable)
        proof_confidence  15 %
        sold bonus        10 %
    """
    if image_similarity is not None:
        weighted = (
            _W_TEXT * text_relevance
            + _W_IMAGE * image_similarity
            + _W_PROOF * proof_confidence
            + _W_SOLD * (1.0 if is_sold else 0.0)
        )
    else:
        adj_text = _W_TEXT + _W_IMAGE
        weighted = (
            adj_text * text_relevance
            + _W_PROOF * proof_confidence
            + _W_SOLD * (1.0 if is_sold else 0.0)
        )
    return round(min(max(weighted, 0.0), 1.0), 4)


def score_comp(comp: CompsRecord, query: str) -> CompsRecord:
    """Score a single CompsRecord against the original search query.

    Fills ``text_relevance_score`` and ``final_match_score`` in-place.
    """
    comp.text_relevance_score = compute_text_relevance(query, comp.title)
    comp.final_match_score = compute_final_score(
        text_relevance=comp.text_relevance_score,
        image_similarity=comp.image_similarity_score,
        proof_confidence=comp.proof_confidence,
        is_sold=(comp.status == "sold"),
    )
    return comp


def score_comps_batch(comps: List[CompsRecord], query: str) -> List[CompsRecord]:
    """Score a list of CompsRecords, returning them sorted by final_match_score desc.

    >>> from src.core.models import CompsRecord
    >>> comps = [
    ...     CompsRecord(source="ebay", listing_id="1", url="u", scraped_at="t",
    ...                 title="Sony WH-1000XM4", status="sold"),
    ...     CompsRecord(source="ebay", listing_id="2", url="u", scraped_at="t",
    ...                 title="Bose QC45", status="sold"),
    ... ]
    >>> scored = score_comps_batch(comps, "sony wh-1000xm4")
    >>> scored[0].listing_id
    '1'
    """
    for comp in comps:
        score_comp(comp, query)
    return sorted(comps, key=lambda c: c.final_match_score, reverse=True)
