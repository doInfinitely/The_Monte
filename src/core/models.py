from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


Source = Literal["ebay", "mercari", "poshmark"]
ListingStatus = Literal["sold", "active", "unknown"]
ConfidenceLabel = Literal["low", "medium", "high"]
ConditionGrade = Literal["new", "like_new", "good", "fair", "parts", "unknown"]


class CapsConfig(BaseModel):
    max_text_comps_fetched: int = 40
    max_comps_kept: int = 20
    max_image_compares: int = 8


class StageTimings(BaseModel):
    id_ms: int = 0
    price_ms: int = 0
    listing_ms: int = 0
    total_ms: int = 0


class CostMetrics(BaseModel):
    estimated_usd: float = 0.0
    tool_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cache_hits: Dict[str, int] = Field(default_factory=dict)
    cache_misses: Dict[str, int] = Field(default_factory=dict)


class CompsRecord(BaseModel):
    source: Source
    listing_id: str
    url: str

    status: ListingStatus = "unknown"
    sold_at: Optional[str] = None  # ISO date string if available
    scraped_at: str  # ISO timestamp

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

    # Evidence/proof fields (defensible pricing)
    sold_indicator_text: str = ""
    sold_price_evidence_text: str = ""
    proof_confidence: float = 0.0

    # Pipeline scoring
    text_relevance_score: float = 0.0
    image_similarity_score: Optional[float] = None
    final_match_score: float = 0.0
    included_in_stats: bool = False

    query_context: Optional[str] = None


class PricingSummary(BaseModel):
    currency: str = "USD"
    median: Optional[float] = None
    iqr: Optional[float] = None
    recommended: Optional[float] = None
    confidence: float = 0.0
    confidence_label: ConfidenceLabel = "low"
    low_evidence: bool = True
    sanity_clamped: bool = False


class ListingJSON(BaseModel):
    title: str
    description: str
    tags: List[str]
    materials: List[str]
    flaws: List[str]
    category_hints: List[str] = Field(default_factory=list)


class RunResult(BaseModel):
    run_id: str
    completed_e2e: bool = False
    error_stage: Optional[str] = None
    error_code: Optional[str] = None

    id_candidates: List[Dict[str, Any]] = Field(default_factory=list)
    comps: List[CompsRecord] = Field(default_factory=list)
    pricing: PricingSummary = Field(default_factory=PricingSummary)
    listing: Optional[ListingJSON] = None

    json_valid: bool = False
    sold_comps_found: int = 0
    sold_comps_kept: int = 0
    image_compares: int = 0

    timings: StageTimings = Field(default_factory=StageTimings)
    cost: CostMetrics = Field(default_factory=CostMetrics)

    caps: CapsConfig = Field(default_factory=CapsConfig)
