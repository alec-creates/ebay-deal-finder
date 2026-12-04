"""SQLAlchemy 2.0 table definitions for watches, comps, alerts, and observed auctions."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all SQLite tables."""


class WatchRow(Base):
    """Persisted watchlist item."""

    __tablename__ = "watches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    raw_query: Mapped[str] = mapped_column(String(255), nullable=False)
    query_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    search_spec_json: Mapped[str] = mapped_column(Text, nullable=False)
    include_keywords_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    exclude_keywords_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    condition_tiers_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    zip_code: Mapped[str] = mapped_column(String(16), nullable=False, default="42001")
    radius_miles: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    pricing_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="auto_percentile")
    manual_max_landed: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    channel_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_bin_watermark: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )


class SoldCompRow(Base):
    """Stored comparable sold listing (manual import, observed auction, or cached 3rd-party)."""

    __tablename__ = "sold_comps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    query_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    shipping_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    landed_cost: Mapped[float] = mapped_column(Float, nullable=False)
    condition_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="used")
    sold_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    local_pickup_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    item_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )


class CompStatsCacheRow(Base):
    """Short-TTL cache of computed comp statistics per query and condition tier."""

    __tablename__ = "comp_stats_cache"
    __table_args__ = (UniqueConstraint("query_key", "condition_tier", name="uq_comp_cache_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    query_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    condition_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    stats_json: Mapped[str] = mapped_column(Text, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


class AlertedItemRow(Base):
    """Deduplication and snooze ledger for emitted Discord alerts."""

    __tablename__ = "alerted_items"
    __table_args__ = (UniqueConstraint("watch_id", "ebay_item_id", name="uq_alert_watch_item"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    watch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    ebay_item_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    last_alerted_price: Mapped[float] = mapped_column(Float, nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    alerted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ObservedAuctionRow(Base):
    """First-party observe-to-end ledger for ending auctions tracked via Browse COMPACT."""

    __tablename__ = "observed_auctions"

    ebay_item_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    watch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    query_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    last_bid_price: Mapped[float] = mapped_column(Float, nullable=False)
    shipping_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    bid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    condition_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="used")
    local_pickup_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    item_web_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    item_end_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    finalized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )


class UserSettingRow(Base):
    """Key-value store for runtime-adjustable settings (ZIP code, pickup radius, etc.)."""

    __tablename__ = "user_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )


class ApiUsageRow(Base):
    """Tracks daily eBay Browse API call volume to stay safely within free quota."""

    __tablename__ = "api_usage"
    __table_args__ = (UniqueConstraint("date_str", "endpoint_group", name="uq_api_usage_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date_str: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    endpoint_group: Mapped[str] = mapped_column(String(64), nullable=False)
    call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AlertFeedbackRow(Base):
    """Training-data log recording every emitted alert, feature snapshot, user vote, and outcome."""

    __tablename__ = "alert_feedback_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    watch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    watch_query: Mapped[str] = mapped_column(String(255), nullable=False)
    ebay_item_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scorer_name: Mapped[str] = mapped_column(String(64), nullable=False, default="rule_based_v1")
    rule_score: Mapped[float] = mapped_column(Float, nullable=False)
    verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    landed_cost: Mapped[float] = mapped_column(Float, nullable=False)
    median_price: Mapped[float] = mapped_column(Float, nullable=False)
    target_price: Mapped[float] = mapped_column(Float, nullable=False)
    discount_pct: Mapped[float] = mapped_column(Float, nullable=False)
    features_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    feedback: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    feedback_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
