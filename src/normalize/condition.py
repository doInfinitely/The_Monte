"""Condition normalization: map raw marketplace condition strings to ConditionGrade."""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from ..core.models import ConditionGrade, CompsRecord

# Ordered from most specific to least specific within each grade.
# Each tuple: (compiled regex, grade).  First match wins.
_RULES: List[Tuple[re.Pattern[str], ConditionGrade]] = []


def _build_rules() -> List[Tuple[re.Pattern[str], ConditionGrade]]:
    """Build the ordered rule list once at import time."""
    specs: List[Tuple[str, ConditionGrade]] = [
        # ── parts / salvage (check first — "for parts" trumps "good" in combined strings) ──
        (r"for\s+parts", "parts"),
        (r"not\s+working", "parts"),
        (r"salvage", "parts"),
        (r"\bparts\s+only\b", "parts"),
        (r"\bjunk\b", "parts"),
        (r"\bas[\s-]?is\b", "parts"),

        # ── new (compound forms only — bare "new" comes later) ──
        (r"\bbrand\s*new\b", "new"),
        (r"\bnwt\b", "new"),
        (r"\bnew\s+with\s+tags?\b", "new"),
        (r"\bnew\s+in\s+box\b", "new"),
        (r"\bnib\b", "new"),
        (r"\bnew\s+with\s+box\b", "new"),
        (r"\bnew\s+sealed\b", "new"),
        (r"\bsealed\b", "new"),
        (r"\bmint\s+in\s+(sealed\s+)?box\b", "new"),
        (r"\bbnwt\b", "new"),

        # ── like_new (patterns containing "new" must precede bare \bnew\b) ──
        (r"\bnwot\b", "like_new"),
        (r"\bnew\s+without\s+tags?\b", "like_new"),
        (r"\bnew\s+other\b", "like_new"),
        (r"\bnew\s+with\s+defects?\b", "like_new"),
        (r"\blike\s*new\b", "like_new"),
        (r"\bnew[\s/\-]*never\s+used\b", "like_new"),

        # ── bare "new" catch-all (after all "new …" compound patterns) ──
        (r"\bnew\b", "new"),

        # ── like_new (remaining — no "new" substring) ──
        (r"\bopen\s*box\b", "like_new"),
        (r"\bnear\s*mint\b", "like_new"),
        (r"\bmint\b", "like_new"),
        (r"\bexcellent\b", "like_new"),
        (r"\bpristine\b", "like_new"),
        (r"\bcertified\s+refurbished\b", "like_new"),
        (r"\bseller\s+refurbished\b", "like_new"),
        (r"\brefurbished\b", "like_new"),
        (r"\bvery\s+good\b", "like_new"),

        # ── fair (check compound phrases containing "used" before bare "used") ──
        (r"\bheavily\s+used\b", "fair"),

        # ── good ──
        (r"\bgood\b", "good"),
        (r"\bpre[\s-]?owned\b", "good"),
        (r"\bused\b", "good"),
        (r"\bgently\s+used\b", "good"),
        (r"\beuc\b", "good"),  # Excellent Used Condition (Poshmark shorthand — still "used")
        (r"\bguc\b", "good"),  # Good Used Condition

        # ── fair ──
        (r"\bfair\b", "fair"),
        (r"\bacceptable\b", "fair"),
        (r"\bpoor\b", "fair"),
        (r"\bwell\s+worn\b", "fair"),
        (r"\bplay\s+condition\b", "fair"),
    ]

    return [(re.compile(pat, re.IGNORECASE), grade) for pat, grade in specs]


_RULES = _build_rules()


def normalize_condition(raw: str) -> ConditionGrade:
    """Map a raw condition string to a ConditionGrade.

    Returns "unknown" when the string is empty or no rule matches.

    >>> normalize_condition("New With Tags")
    'new'
    >>> normalize_condition("Pre-Owned")
    'good'
    >>> normalize_condition("")
    'unknown'
    """
    if not raw or not raw.strip():
        return "unknown"

    text = raw.strip()

    for pattern, grade in _RULES:
        if pattern.search(text):
            return grade

    return "unknown"


def apply_condition(record: CompsRecord) -> CompsRecord:
    """Fill ``condition_grade`` from ``condition_raw`` on a CompsRecord *in place*.

    Returns the same record for chaining convenience.
    """
    record.condition_grade = normalize_condition(record.condition_raw)
    return record


def apply_conditions(records: List[CompsRecord]) -> List[CompsRecord]:
    """Batch version of :func:`apply_condition`."""
    for r in records:
        apply_condition(r)
    return records
