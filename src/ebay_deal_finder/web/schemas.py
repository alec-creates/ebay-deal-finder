"""Request and response schemas for the local web dashboard API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from ebay_deal_finder.models import (
    AlertFeedbackRecord,
    AlertOutcome,
    AlternativeSuggestion,
    CompStats,
    ConditionTier,
    ExternalLink,
    FeedbackVote,
    PriceHighTip,
    ScoredDeal,
    SearchSpec,
    WatchConfig,
    WatchPriority,
)


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    mock_mode: bool
    alert_only: bool = True
    providers: list[str]
    zip_code: str
    radius_miles: int
    active_watches: int
    total_watches: int
    total_alerts: int
    labeled_alerts: int
    api_usage_today: int
    api_daily_budget: int


class CheckRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    zip_code: str | None = Field(default=None, pattern=r"^\d{5}(-\d{4})?$")
    radius_miles: int | None = Field(default=None, ge=1, le=500)
    manual_max_landed: float | None = Field(default=None, gt=0.0)
    allowed_conditions: list[ConditionTier] | None = None
    extra_excludes: list[str] | None = None


class SoldCompPoint(BaseModel):
    title: str
    price: float
    shipping_cost: float
    landed_cost: float
    condition_tier: ConditionTier
    sold_date: datetime
    source: str
    local_pickup_only: bool = False
    item_url: str | None = None
    is_outlier: bool = False


class CheckResponse(BaseModel):
    spec: SearchSpec
    zip_code: str
    radius_miles: int
    comp_stats_by_condition: dict[ConditionTier, CompStats]
    sold_comps: list[SoldCompPoint]
    scored_deals: list[ScoredDeal]
    price_high_tip: PriceHighTip | None = None
    alternatives: list[AlternativeSuggestion] = Field(default_factory=list)
    external_links: list[ExternalLink] = Field(default_factory=list)
    providers_used: list[str] = Field(default_factory=list)
    created_at: datetime


class WatchCreateRequest(BaseModel):
    raw_query: str = Field(min_length=1, max_length=255)
    priority: WatchPriority = WatchPriority.NORMAL
    manual_max_landed: float | None = Field(default=None, gt=0.0)
    condition_tiers: list[ConditionTier] | None = None
    exclude_keywords: list[str] = Field(default_factory=list)
    zip_code: str | None = Field(default=None, pattern=r"^\d{5}(-\d{4})?$")
    radius_miles: int | None = Field(default=None, ge=1, le=500)


class WatchUpdateRequest(BaseModel):
    priority: WatchPriority | None = None
    manual_max_landed: float | None = Field(default=None, gt=0.0)
    clear_manual_max: bool = False
    condition_tiers: list[ConditionTier] | None = None
    exclude_keywords: list[str] | None = None
    add_excludes: list[str] | None = None
    remove_excludes: list[str] | None = None
    zip_code: str | None = Field(default=None, pattern=r"^\d{5}(-\d{4})?$")
    radius_miles: int | None = Field(default=None, ge=1, le=500)
    active: bool | None = None


class WatchListResponse(BaseModel):
    watches: list[WatchConfig]


class WatchPollResponse(BaseModel):
    watch_id: int
    bin_alerts: int
    auction_alerts: int
    total_emitted: int


class AlertItemResponse(BaseModel):
    id: int
    watch_id: int
    watch_query: str
    ebay_item_id: str
    ebay_url: str | None = None
    title: str
    alert_type: str
    scorer_name: str
    rule_score: float
    verdict: str
    landed_cost: float
    median_price: float
    target_price: float
    discount_pct: float
    feedback: FeedbackVote | None = None
    feedback_note: str | None = None
    outcome: AlertOutcome | None = None
    created_at: datetime
    feedback_at: datetime | None = None
    outcome_at: datetime | None = None

    @classmethod
    def from_record(cls, rec: AlertFeedbackRecord, ebay_url: str | None) -> AlertItemResponse:
        return cls(
            id=rec.id,
            watch_id=rec.watch_id,
            watch_query=rec.watch_query,
            ebay_item_id=rec.ebay_item_id,
            ebay_url=ebay_url,
            title=rec.title,
            alert_type=rec.alert_type,
            scorer_name=rec.scorer_name,
            rule_score=rec.rule_score,
            verdict=rec.verdict.value,
            landed_cost=rec.landed_cost,
            median_price=rec.median_price,
            target_price=rec.target_price,
            discount_pct=rec.discount_pct,
            feedback=rec.feedback,
            feedback_note=rec.feedback_note,
            outcome=rec.outcome,
            created_at=rec.created_at,
            feedback_at=rec.feedback_at,
            outcome_at=rec.outcome_at,
        )


class AlertsSummary(BaseModel):
    total: int
    labeled: int
    thumbs_up: int
    thumbs_down: int
    outcomes: dict[str, int] = Field(default_factory=dict)


class AlertsListResponse(BaseModel):
    alerts: list[AlertItemResponse]
    summary: AlertsSummary


class AlertFeedbackRequest(BaseModel):
    vote: FeedbackVote
    note: str | None = Field(default=None, max_length=500)


class AlertOutcomeRequest(BaseModel):
    outcome: AlertOutcome
    note: str | None = Field(default=None, max_length=500)


class RuntimeSettingsResponse(BaseModel):
    zip_code: str
    radius_miles: int
    timezone: str
    quiet_hours_enabled: bool
    quiet_hours_start: int
    quiet_hours_end: int
    quiet_hours_bypass_steals: bool
    quiet_hours_bypass_urgent_auctions: bool
    rule_steal_discount_pct: float
    rule_good_deal_discount_pct: float
    rule_min_similarity: float
    rule_min_seller_feedback_pct: float
    rule_min_seller_feedback_score: int
    realert_min_price_drop_pct: float
    mock_mode: bool
    providers: list[str]
    api_usage_today: int
    api_daily_budget: int


class RuntimeSettingsUpdateRequest(BaseModel):
    zip_code: str | None = Field(default=None, pattern=r"^\d{5}(-\d{4})?$")
    radius_miles: int | None = Field(default=None, ge=1, le=500)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_bypass_steals: bool | None = None
    quiet_hours_bypass_urgent_auctions: bool | None = None
    rule_steal_discount_pct: float | None = Field(default=None, ge=1.0, le=95.0)
    rule_good_deal_discount_pct: float | None = Field(default=None, ge=1.0, le=95.0)
    rule_min_similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    rule_min_seller_feedback_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    rule_min_seller_feedback_score: int | None = Field(default=None, ge=0)
    realert_min_price_drop_pct: float | None = Field(default=None, ge=1.0, le=90.0)


class ImportCompsRequest(BaseModel):
    query: str = Field(min_length=1, max_length=255)
    mode: Literal["prices", "csv", "json"]
    prices_text: str | None = None
    condition_tier: ConditionTier = ConditionTier.USED
    csv_text: str | None = None
    json_text: str | None = None


class ImportCompsResponse(BaseModel):
    query_key: str
    normalized_query: str
    imported_count: int
    comp_stats_by_condition: dict[ConditionTier, CompStats]


class StoredCompItem(BaseModel):
    query_key: str
    title: str
    price: float
    shipping_cost: float
    landed_cost: float
    condition_tier: ConditionTier
    sold_date: datetime
    source: str
    local_pickup_only: bool = False
    item_url: str | None = None


class StoredCompQueryCount(BaseModel):
    query_key: str
    count: int


class StoredCompsResponse(BaseModel):
    comps: list[StoredCompItem]
    queries: list[StoredCompQueryCount]


class DemoSeedResponse(BaseModel):
    watches_created: int
    alerts_emitted: int
