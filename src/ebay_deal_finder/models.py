"""Core Pydantic domain models for listings, comps, rules scoring, and ML feedback logging."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Category(StrEnum):
    """High-level product category used for normalization, decay, and routing."""

    AUTO_PARTS = "auto_parts"
    APPAREL = "apparel"
    PC_HARDWARE = "pc_hardware"
    GENERAL = "general"


class ConditionTier(StrEnum):
    """Four-bucket condition taxonomy (never mixes For Parts into Used)."""

    NEW = "new"
    OPEN_BOX_REFURB = "open_box_refurb"
    USED = "used"
    FOR_PARTS = "for_parts"


class BuyingOption(StrEnum):
    """eBay buying option types."""

    FIXED_PRICE = "FIXED_PRICE"
    AUCTION = "AUCTION"
    BEST_OFFER = "BEST_OFFER"


class DealVerdict(StrEnum):
    """Price verdict bands relative to sold comparable distribution."""

    STEAL = "steal"
    GOOD_DEAL = "good_deal"
    FAIR = "fair"
    HIGH = "high"


class ConfidenceLevel(StrEnum):
    """Statistical confidence in the comparable sales sample."""

    HIGH = "high"  # n >= 10
    MEDIUM = "medium"  # 5 <= n < 10
    LOW = "low"  # n < 5 (falls back to active BIN floor)


class WatchPriority(StrEnum):
    """Polling cadence tiers for saved watches."""

    HOT = "hot"  # every 10 min
    NORMAL = "normal"  # every 30 min
    RELAXED = "relaxed"  # every 120 min


class PricingMode(StrEnum):
    """How a watch determines its deal target price."""

    AUTO_PERCENTILE = "auto_percentile"
    MANUAL_MAX_LANDED = "manual_max_landed"


class AuctionStage(StrEnum):
    """Action stage for an active auction based on remaining time and bid price."""

    IGNORE = "ignore"
    TRACK = "track"
    FAST_POLL = "fast_poll"
    ACTIONABLE_ALERT = "actionable_alert"
    URGENT_ALERT = "urgent_alert"


class FeedbackVote(StrEnum):
    """User thumb feedback recorded from Discord alert buttons."""

    THUMBS_UP = "thumbs_up"
    THUMBS_DOWN = "thumbs_down"


class AlertOutcome(StrEnum):
    """Real-world outcome of an alerted deal for future supervised ranker training."""

    BOUGHT = "bought"
    PASSED = "passed"
    MISSED = "missed"
    BAD_MATCH = "bad_match"


class SearchSpec(BaseModel):
    """Normalized representation of a user search query produced by the rule pipeline."""

    raw_query: str
    normalized_query: str
    category: Category = Category.GENERAL
    part_numbers: list[str] = Field(default_factory=list)
    specs: dict[str, str] = Field(default_factory=dict)
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    synonyms: list[str] = Field(default_factory=list)
    ebay_aspect_filters: dict[str, list[str]] = Field(default_factory=dict)
    ebay_category_ids: list[str] = Field(default_factory=list)
    local_pickup_preferred: bool = False
    matched_rules: list[str] = Field(default_factory=list)

    @property
    def query_key(self) -> str:
        """Canonical cache/storage key derived from the normalized query."""
        return " ".join(self.normalized_query.lower().split())


class SellerInfo(BaseModel):
    """Summary of an eBay seller's reputation."""

    username: str = "unknown"
    feedback_percentage: float = 100.0
    feedback_score: int = 100


class Listing(BaseModel):
    """Active eBay listing returned by the Browse API (or fixture provider)."""

    item_id: str
    title: str
    price: float = Field(ge=0.0)
    shipping_cost: float = Field(default=0.0, ge=0.0)
    currency: str = "USD"
    condition_id: str | None = None
    condition_raw: str = "Used"
    condition_tier: ConditionTier = ConditionTier.USED
    buying_options: list[BuyingOption] = Field(default_factory=lambda: [BuyingOption.FIXED_PRICE])
    current_bid: float | None = Field(default=None, ge=0.0)
    bid_count: int = Field(default=0, ge=0)
    unique_bidder_count: int | None = Field(default=None, ge=0)
    minimum_price_to_bid: float | None = Field(default=None, ge=0.0)
    reserve_price_met: bool | None = None
    item_end_date: datetime | None = None
    item_creation_date: datetime | None = None
    local_pickup_only: bool = False
    item_location_zip: str | None = None
    distance_miles: float | None = Field(default=None, ge=0.0)
    returns_accepted: bool = True
    seller: SellerInfo = Field(default_factory=SellerInfo)
    item_web_url: str = ""
    image_url: str | None = None
    category_id: str | None = None
    aspects: dict[str, str] = Field(default_factory=dict)

    @property
    def is_auction(self) -> bool:
        """Whether this listing accepts auction bids."""
        return BuyingOption.AUCTION in self.buying_options

    @property
    def has_buy_it_now(self) -> bool:
        """Whether this listing has a fixed Buy It Now price."""
        return BuyingOption.FIXED_PRICE in self.buying_options

    @property
    def accepts_best_offer(self) -> bool:
        """Whether this listing allows Best Offer negotiations."""
        return BuyingOption.BEST_OFFER in self.buying_options

    @property
    def effective_base_price(self) -> float:
        """Current bid for pure auctions, otherwise listed fixed price."""
        if self.is_auction and not self.has_buy_it_now and self.current_bid is not None:
            return self.current_bid
        return self.price

    @property
    def landed_cost(self) -> float:
        """Effective price including shipping (0 shipping for local pickup)."""
        shipping = 0.0 if self.local_pickup_only else self.shipping_cost
        return round(self.effective_base_price + shipping, 2)


class SoldComp(BaseModel):
    """Historical sold comparable listing from any SoldCompsProvider."""

    title: str
    price: float = Field(ge=0.0)
    shipping_cost: float = Field(default=0.0, ge=0.0)
    condition_tier: ConditionTier = ConditionTier.USED
    sold_date: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: str = "mock"
    local_pickup_only: bool = False
    item_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def landed_cost(self) -> float:
        """Total sold landed price (price + shipping)."""
        shipping = 0.0 if self.local_pickup_only else self.shipping_cost
        return round(self.price + shipping, 2)


class CompStats(BaseModel):
    """Cleaned, recency-weighted price distribution for a comparable cohort."""

    condition_tier: ConditionTier
    sample_size: int
    raw_sample_size: int
    outliers_removed: int
    p10: float
    p15: float
    p25: float
    p50: float
    p65: float
    p75: float
    confidence: ConfidenceLevel
    half_life_days: float
    used_active_bin_fallback: bool = False
    note: str | None = None


class AuctionEvaluation(BaseModel):
    """Decision output for an active auction listing."""

    stage: AuctionStage
    minutes_remaining: float
    current_landed_bid: float
    target_deal_price: float
    max_recommended_bid: float
    reason: str
    should_alert: bool = False


class DealFeatures(BaseModel):
    """Structured ML feature snapshot extracted for scoring and future model training."""

    category: str
    condition_tier: str
    landed_cost: float
    base_price: float
    shipping_cost: float
    median_price: float
    target_price: float
    p15_price: float
    p25_price: float
    p75_price: float
    discount_pct: float
    sample_size: int
    confidence_level: str
    similarity_score: float
    seller_feedback_pct: float
    seller_feedback_score: int
    returns_accepted: bool
    local_pickup_only: bool
    distance_miles: float | None = None
    radius_miles: int = 20
    is_auction: bool = False
    has_buy_it_now: bool = True
    accepts_best_offer: bool = False
    bid_count: int = 0
    minutes_remaining: float | None = None
    damage_cue_count: int = 0
    manual_target_used: bool = False


class RuleContribution(BaseModel):
    """Single scoring rule contribution for transparent score breakdowns."""

    rule: str
    delta: float
    detail: str
    kind: str = "score"  # "score" | "penalty" | "info"


class ScoredDeal(BaseModel):
    """Scored evaluation of a single active listing."""

    listing: Listing
    landed_cost: float
    discount_pct: float
    score: float = Field(ge=0.0, le=100.0)
    verdict: DealVerdict
    target_price: float
    median_price: float
    confidence: ConfidenceLevel
    similarity_score: float = Field(ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    risk_penalty: float = Field(default=0.0, ge=0.0)
    auction_eval: AuctionEvaluation | None = None
    is_local_pickup_within_radius: bool | None = None
    features: DealFeatures | None = None
    applied_rules: list[str] = Field(default_factory=list)
    rule_breakdown: list[RuleContribution] = Field(default_factory=list)
    scorer_name: str = "rule_based_v1"


class PriceHighTip(BaseModel):
    """Actionable guidance shown when current active supply is overpriced vs comps."""

    active_floor: float
    comp_median: float
    premium_pct: float
    sample_size: int
    summary: str
    recommendations: list[str] = Field(default_factory=list)
    best_offer_candidates: list[dict[str, Any]] = Field(default_factory=list)


class AlternativeSuggestion(BaseModel):
    """Concrete substitute item suggestion when exact item is scarce or overpriced."""

    title: str
    query: str
    rationale: str


class ExternalLink(BaseModel):
    """Pre-filled external marketplace search URL routed by category."""

    marketplace: str
    url: str
    category: Category


class CheckReport(BaseModel):
    """Complete output of an on-demand `/check` evaluation."""

    spec: SearchSpec
    zip_code: str
    radius_miles: int
    comp_stats_by_condition: dict[ConditionTier, CompStats] = Field(default_factory=dict)
    sold_comps: list[SoldComp] = Field(default_factory=list)
    scored_deals: list[ScoredDeal] = Field(default_factory=list)
    price_high_tip: PriceHighTip | None = None
    alternatives: list[AlternativeSuggestion] = Field(default_factory=list)
    external_links: list[ExternalLink] = Field(default_factory=list)
    providers_used: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WatchConfig(BaseModel):
    """Persisted watchlist entry representing a followed item or search idea."""

    id: int | None = None
    raw_query: str
    spec: SearchSpec
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    condition_tiers: list[ConditionTier] = Field(
        default_factory=lambda: [
            ConditionTier.NEW,
            ConditionTier.OPEN_BOX_REFURB,
            ConditionTier.USED,
        ]
    )
    zip_code: str = "42001"
    radius_miles: int = 20
    pricing_mode: PricingMode = PricingMode.AUTO_PERCENTILE
    manual_max_landed: float | None = None
    priority: WatchPriority = WatchPriority.NORMAL
    active: bool = True
    channel_id: int | None = None
    last_bin_watermark: datetime | None = None
    last_polled_at: datetime | None = None


class AlertEvent(BaseModel):
    """Alert payload emitted by the scheduler for Discord delivery (alert-only)."""

    watch_id: int
    watch_query: str
    scored_deal: ScoredDeal
    alert_type: str  # "bin_deal" | "auction_ending" | "auction_urgent"
    price_drop_pct: float | None = None
    external_links: list[ExternalLink] = Field(default_factory=list)
    alert_log_id: int | None = None
    triggered_rules: list[str] = Field(default_factory=list)


class AlertFeedbackRecord(BaseModel):
    """Logged alert + user feedback + outcome row exported for future ML ranker training."""

    id: int
    watch_id: int
    watch_query: str
    ebay_item_id: str
    title: str
    alert_type: str
    scorer_name: str
    rule_score: float
    verdict: DealVerdict
    landed_cost: float
    median_price: float
    target_price: float
    discount_pct: float
    features: DealFeatures | None = None
    feedback: FeedbackVote | None = None
    feedback_note: str | None = None
    outcome: AlertOutcome | None = None
    created_at: datetime
    feedback_at: datetime | None = None
    outcome_at: datetime | None = None
