"""Core Pydantic models, enums, and type aliases for the Prompt Price MVP.

Demo usage::

    >>> from src.core.models import CompsRecord, RunResult, StageName, ErrorCode
    >>> comp = CompsRecord(source="ebay", listing_id="123", url="https://ebay.com/123", scraped_at="2025-01-01T00:00:00Z")
    >>> rr = RunResult(run_id="demo-001")
    >>> rr.error_stage = StageName.COMPS
    >>> rr.error_code = ErrorCode.SCRAPER_TIMEOUT
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Type aliases (Literal unions used for Pydantic field typing)
# ---------------------------------------------------------------------------

Source = Literal["ebay", "mercari", "poshmark"]
ListingStatus = Literal["sold", "active", "unknown"]
ConfidenceLabel = Literal["low", "medium", "high"]
ConditionGrade = Literal["new", "like_new", "good", "fair", "parts", "unknown"]


# ---------------------------------------------------------------------------
# Enums for pipeline stage names and error codes
# ---------------------------------------------------------------------------


class StageName(str, Enum):
    """Canonical stage names used throughout the pipeline."""

    ID = "id"
    COMPS = "comps"
    NORMALIZE = "normalize"
    PRICING = "pricing"
    LISTING = "listing"
    STREAM = "stream"


class ErrorCode(str, Enum):
    """Standard error codes emitted by stages."""

    NONE = "none"
    SCRAPER_TIMEOUT = "scraper_timeout"
    SCRAPER_BLOCKED = "scraper_blocked"
    SCRAPER_PARSE_ERROR = "scraper_parse_error"
    NO_COMPS_FOUND = "no_comps_found"
    LOW_EVIDENCE = "low_evidence"
    LISTING_VALIDATION = "listing_validation"
    LISTING_FIX_FAILED = "listing_fix_failed"
    ID_FAILED = "id_failed"
    BUDGET_EXCEEDED = "budget_exceeded"
    INTERNAL = "internal"


# ---------------------------------------------------------------------------
# Config / metrics models
# ---------------------------------------------------------------------------


class CapsConfig(BaseModel):
    max_text_comps_fetched: int = 40
    max_comps_kept: int = 20
    max_image_compares: int = 8

    @field_validator("max_text_comps_fetched", "max_comps_kept", "max_image_compares")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v < 0:
            raise ValueError("cap values must be non-negative")
        return v

    @model_validator(mode="after")
    def _kept_lte_fetched(self) -> "CapsConfig":
        if self.max_comps_kept > self.max_text_comps_fetched:
            raise ValueError(
                "max_comps_kept cannot exceed max_text_comps_fetched"
            )
        return self


class StageTimings(BaseModel):
    id_ms: int = 0
    price_ms: int = 0
    listing_ms: int = 0
    total_ms: int = 0

    @field_validator("id_ms", "price_ms", "listing_ms", "total_ms")
    @classmethod
    def _non_negative(cls, v: int) -> int:
        if v < 0:
            raise ValueError("timing values must be non-negative")
        return v


class CostMetrics(BaseModel):
    estimated_usd: float = 0.0
    tool_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cache_hits: Dict[str, int] = Field(default_factory=dict)
    cache_misses: Dict[str, int] = Field(default_factory=dict)

    @field_validator("estimated_usd")
    @classmethod
    def _non_negative_cost(cls, v: float) -> float:
        if v < 0:
            raise ValueError("estimated_usd must be non-negative")
        return v


# ---------------------------------------------------------------------------
# Comparable record
# ---------------------------------------------------------------------------


class CompsRecord(BaseModel):
    source: Source
    listing_id: str
    url: str

    status: ListingStatus = "unknown"
    sold_at: Optional[str] = None
    scraped_at: str

    title: str = ""
    condition_raw: str = ""
    condition_grade: ConditionGrade = "unknown"

    currency: str = "USD"
    item_price: Optional[float] = None
    shipping_price: Optional[float] = None
    total_price: Optional[float] = None
    total_price_usd: Optional[float] = None

    quantity: int = 1
    is_bundle: bool = False
    sale_type: str = "unknown"

    image_urls: List[str] = Field(default_factory=list)

    sold_indicator_text: str = ""
    sold_price_evidence_text: str = ""
    proof_confidence: float = 0.0

    text_relevance_score: float = 0.0
    image_similarity_score: Optional[float] = None
    final_match_score: float = 0.0
    included_in_stats: bool = False

    query_context: Optional[str] = None

    @field_validator("proof_confidence", "text_relevance_score", "final_match_score")
    @classmethod
    def _score_range(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


# ---------------------------------------------------------------------------
# Pricing summary
# ---------------------------------------------------------------------------


class PricingSummary(BaseModel):
    currency: str = "USD"
    median: Optional[float] = None
    iqr: Optional[float] = None
    recommended: Optional[float] = None
    confidence: float = 0.0
    confidence_label: ConfidenceLabel = "low"
    low_evidence: bool = True
    sanity_clamped: bool = False

    @field_validator("confidence")
    @classmethod
    def _clamp_confidence(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


# ---------------------------------------------------------------------------
# Etsy listing payload
# ---------------------------------------------------------------------------

ETSY_TITLE_MAX = 140
ETSY_TAG_MAX_LEN = 20
ETSY_TAG_COUNT = 13


class ListingJSON(BaseModel):
    title: str
    description: str
    tags: List[str]
    materials: List[str]
    flaws: List[str]
    category_hints: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Top-level run result
# ---------------------------------------------------------------------------


class RunResult(BaseModel):
    run_id: str
    completed_e2e: bool = False
    error_stage: Optional[str] = None
    error_code: Optional[str] = None

    id_candidates: List[Dict[str, Any]] = Field(default_factory=list)
    comps: List[CompsRecord] = Field(default_factory=list)
    pricing: Optional[PricingSummary] = Field(default_factory=PricingSummary)
    listing: Optional[ListingJSON] = None

    json_valid: bool = False
    sold_comps_found: int = 0
    sold_comps_kept: int = 0
    image_compares: int = 0

    timings: StageTimings = Field(default_factory=StageTimings)
    cost: CostMetrics = Field(default_factory=CostMetrics)

    caps: CapsConfig = Field(default_factory=CapsConfig)
