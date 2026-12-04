"""SQLite WAL repository for watches, comps, dedup alerts, and observed auctions."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, delete, event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ebay_deal_finder.models import (
    AlertEvent,
    AlertFeedbackRecord,
    AlertOutcome,
    CompStats,
    ConditionTier,
    DealFeatures,
    DealVerdict,
    FeedbackVote,
    Listing,
    PricingMode,
    SearchSpec,
    SoldComp,
    WatchConfig,
    WatchPriority,
)
from ebay_deal_finder.storage.tables import (
    AlertedItemRow,
    AlertFeedbackRow,
    ApiUsageRow,
    Base,
    CompStatsCacheRow,
    ObservedAuctionRow,
    SoldCompRow,
    UserSettingRow,
    WatchRow,
)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class DatabaseRepository:
    """Thread-safe SQLite repository operating in WAL mode."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite:///{self._db_path}"
        else:
            url = "sqlite:///:memory:"

        self._engine: Engine = create_engine(
            url,
            future=True,
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self._engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            if self._db_path != ":memory:":
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)

    def init_db(self) -> None:
        """Create all tables if they do not yet exist."""
        Base.metadata.create_all(self._engine)

    def close(self) -> None:
        """Dispose the underlying SQLAlchemy engine."""
        self._engine.dispose()

    def _session(self) -> Session:
        return self._session_factory()

    # ------------------------------------------------------------------
    # Runtime user settings (ZIP code & pickup radius)
    # ------------------------------------------------------------------

    def get_setting(self, key: str, default: str) -> str:
        with self._session() as session:
            row = session.get(UserSettingRow, key)
            return row.value if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._session() as session:
            row = session.get(UserSettingRow, key)
            if row is None:
                session.add(UserSettingRow(key=key, value=value, updated_at=datetime.now(UTC)))
            else:
                row.value = value
                row.updated_at = datetime.now(UTC)
            session.commit()

    def get_all_settings(self) -> dict[str, str]:
        """Return all persisted key-value runtime settings."""
        with self._session() as session:
            rows = session.scalars(select(UserSettingRow)).all()
            return {row.key: row.value for row in rows}

    def set_settings(self, updates: dict[str, str]) -> None:
        """Atomically persist multiple runtime setting overrides."""
        if not updates:
            return
        now = datetime.now(UTC)
        with self._session() as session:
            for key, value in updates.items():
                row = session.get(UserSettingRow, key)
                if row is None:
                    session.add(UserSettingRow(key=key, value=value, updated_at=now))
                else:
                    row.value = value
                    row.updated_at = now
            session.commit()

    def get_location_defaults(
        self,
        fallback_zip: str = "42001",
        fallback_radius: int = 20,
    ) -> tuple[str, int]:
        """Return `(zip_code, radius_miles)` from persisted settings or config fallback."""
        zip_code = self.get_setting("zip_code", fallback_zip)
        raw_radius = self.get_setting("radius_miles", str(fallback_radius))
        try:
            radius = int(raw_radius)
        except ValueError:
            radius = fallback_radius
        return zip_code, radius

    def set_location_defaults(self, zip_code: str, radius_miles: int) -> None:
        """Update runtime default ZIP code and local-pickup radius."""
        self.set_setting("zip_code", zip_code)
        self.set_setting("radius_miles", str(radius_miles))

    # ------------------------------------------------------------------
    # Watchlist CRUD
    # ------------------------------------------------------------------

    def _row_to_watch(self, row: WatchRow) -> WatchConfig:
        spec = SearchSpec.model_validate_json(row.search_spec_json)
        return WatchConfig(
            id=row.id,
            raw_query=row.raw_query,
            spec=spec,
            include_keywords=json.loads(row.include_keywords_json),
            exclude_keywords=json.loads(row.exclude_keywords_json),
            condition_tiers=[ConditionTier(c) for c in json.loads(row.condition_tiers_json)],
            zip_code=row.zip_code,
            radius_miles=row.radius_miles,
            pricing_mode=PricingMode(row.pricing_mode),
            manual_max_landed=row.manual_max_landed,
            priority=WatchPriority(row.priority),
            active=row.active,
            channel_id=row.channel_id,
            last_bin_watermark=_ensure_utc(row.last_bin_watermark),
            last_polled_at=_ensure_utc(row.last_polled_at),
        )

    def create_watch(self, watch: WatchConfig) -> WatchConfig:
        with self._session() as session:
            row = WatchRow(
                raw_query=watch.raw_query,
                query_key=watch.spec.query_key,
                search_spec_json=watch.spec.model_dump_json(),
                include_keywords_json=json.dumps(watch.include_keywords),
                exclude_keywords_json=json.dumps(watch.exclude_keywords),
                condition_tiers_json=json.dumps([c.value for c in watch.condition_tiers]),
                zip_code=watch.zip_code,
                radius_miles=watch.radius_miles,
                pricing_mode=watch.pricing_mode.value,
                manual_max_landed=watch.manual_max_landed,
                priority=watch.priority.value,
                active=watch.active,
                channel_id=watch.channel_id,
                last_bin_watermark=watch.last_bin_watermark,
                last_polled_at=watch.last_polled_at,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return self._row_to_watch(row)

    def get_watch(self, watch_id: int) -> WatchConfig | None:
        with self._session() as session:
            row = session.get(WatchRow, watch_id)
            return self._row_to_watch(row) if row is not None else None

    def list_watches(self, active_only: bool = True) -> list[WatchConfig]:
        with self._session() as session:
            stmt = select(WatchRow).order_by(WatchRow.id.asc())
            if active_only:
                stmt = stmt.where(WatchRow.active.is_(True))
            rows = session.scalars(stmt).all()
            return [self._row_to_watch(r) for r in rows]

    def update_watch(
        self,
        watch_id: int,
        *,
        priority: WatchPriority | None = None,
        manual_max_landed: float | None = None,
        clear_manual_max: bool = False,
        condition_tiers: list[ConditionTier] | None = None,
        exclude_keywords: list[str] | None = None,
        add_excludes: list[str] | None = None,
        remove_excludes: list[str] | None = None,
        zip_code: str | None = None,
        radius_miles: int | None = None,
        active: bool | None = None,
    ) -> WatchConfig | None:
        with self._session() as session:
            row = session.get(WatchRow, watch_id)
            if row is None:
                return None

            if priority is not None:
                row.priority = priority.value
            if clear_manual_max:
                row.manual_max_landed = None
                row.pricing_mode = PricingMode.AUTO_PERCENTILE.value
            elif manual_max_landed is not None:
                row.manual_max_landed = manual_max_landed
                row.pricing_mode = PricingMode.MANUAL_MAX_LANDED.value

            if condition_tiers is not None:
                row.condition_tiers_json = json.dumps([c.value for c in condition_tiers])

            excludes: list[str] = (
                [kw.strip().lower() for kw in exclude_keywords if kw.strip()]
                if exclude_keywords is not None
                else json.loads(row.exclude_keywords_json)
            )
            if add_excludes:
                for kw in add_excludes:
                    clean = kw.strip().lower()
                    if clean and clean not in excludes:
                        excludes.append(clean)
            if remove_excludes:
                to_remove = {kw.strip().lower() for kw in remove_excludes}
                excludes = [kw for kw in excludes if kw not in to_remove]
            row.exclude_keywords_json = json.dumps(sorted(set(excludes)))

            if zip_code is not None:
                row.zip_code = zip_code
            if radius_miles is not None:
                row.radius_miles = radius_miles
            if active is not None:
                row.active = active

            row.updated_at = datetime.now(UTC)
            session.commit()
            session.refresh(row)
            return self._row_to_watch(row)

    def deactivate_watch(self, watch_id: int) -> bool:
        with self._session() as session:
            row = session.get(WatchRow, watch_id)
            if row is None:
                return False
            row.active = False
            row.updated_at = datetime.now(UTC)
            session.commit()
            return True

    def delete_watch(self, watch_id: int) -> bool:
        """Permanently delete a watch row from SQLite."""
        with self._session() as session:
            row = session.get(WatchRow, watch_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    def count_watches(self, active_only: bool = False) -> int:
        with self._session() as session:
            stmt = select(func.count(WatchRow.id))
            if active_only:
                stmt = stmt.where(WatchRow.active.is_(True))
            return int(session.scalar(stmt) or 0)

    def update_watch_poll_state(
        self,
        watch_id: int,
        *,
        watermark: datetime | None = None,
        polled_at: datetime | None = None,
    ) -> None:
        with self._session() as session:
            row = session.get(WatchRow, watch_id)
            if row is None:
                return
            if watermark is not None:
                row.last_bin_watermark = watermark
            row.last_polled_at = polled_at or datetime.now(UTC)
            session.commit()

    # ------------------------------------------------------------------
    # Sold comps & stats cache
    # ------------------------------------------------------------------

    def save_sold_comps(self, query_key: str, comps: list[SoldComp]) -> int:
        if not comps:
            return 0
        normalized_key = " ".join(query_key.lower().split())
        with self._session() as session:
            for comp in comps:
                session.add(
                    SoldCompRow(
                        query_key=normalized_key,
                        title=comp.title,
                        price=comp.price,
                        shipping_cost=comp.shipping_cost,
                        landed_cost=comp.landed_cost,
                        condition_tier=comp.condition_tier.value,
                        sold_date=comp.sold_date,
                        source=comp.source,
                        local_pickup_only=comp.local_pickup_only,
                        item_url=comp.item_url,
                    )
                )
            session.commit()
        return len(comps)

    def get_sold_comps(
        self,
        query_key: str,
        *,
        sources: list[str] | None = None,
        limit: int = 100,
    ) -> list[SoldComp]:
        normalized_key = " ".join(query_key.lower().split())
        with self._session() as session:
            stmt = (
                select(SoldCompRow)
                .where(SoldCompRow.query_key == normalized_key)
                .order_by(SoldCompRow.sold_date.desc())
                .limit(limit)
            )
            if sources:
                stmt = stmt.where(SoldCompRow.source.in_(sources))
            rows = session.scalars(stmt).all()
            return [
                SoldComp(
                    title=r.title,
                    price=r.price,
                    shipping_cost=r.shipping_cost,
                    condition_tier=ConditionTier(r.condition_tier),
                    sold_date=_ensure_utc(r.sold_date) or datetime.now(UTC),
                    source=r.source,
                    local_pickup_only=r.local_pickup_only,
                    item_url=r.item_url,
                )
                for r in rows
            ]

    def list_sold_comps(
        self,
        query_key: str | None = None,
        *,
        sources: list[str] | None = None,
        limit: int = 200,
    ) -> list[tuple[str, SoldComp]]:
        """List stored sold comps across all queries or for a single normalized query."""
        with self._session() as session:
            stmt = select(SoldCompRow).order_by(SoldCompRow.sold_date.desc()).limit(limit)
            if query_key:
                normalized_key = " ".join(query_key.lower().split())
                stmt = stmt.where(SoldCompRow.query_key == normalized_key)
            if sources:
                stmt = stmt.where(SoldCompRow.source.in_(sources))
            rows = session.scalars(stmt).all()
            return [
                (
                    r.query_key,
                    SoldComp(
                        title=r.title,
                        price=r.price,
                        shipping_cost=r.shipping_cost,
                        condition_tier=ConditionTier(r.condition_tier),
                        sold_date=_ensure_utc(r.sold_date) or datetime.now(UTC),
                        source=r.source,
                        local_pickup_only=r.local_pickup_only,
                        item_url=r.item_url,
                    ),
                )
                for r in rows
            ]

    def list_sold_comp_queries(self) -> list[tuple[str, int]]:
        """Return `(query_key, count)` pairs for queries with stored sold comps."""
        with self._session() as session:
            stmt = (
                select(SoldCompRow.query_key, func.count(SoldCompRow.id))
                .group_by(SoldCompRow.query_key)
                .order_by(func.count(SoldCompRow.id).desc())
            )
            return [(str(key), int(cnt)) for key, cnt in session.execute(stmt).all()]

    def invalidate_cached_comp_stats(self, query_key: str) -> None:
        """Delete cached comp stats for a query so newly imported comps take effect immediately."""
        normalized_key = " ".join(query_key.lower().split())
        with self._session() as session:
            session.execute(
                delete(CompStatsCacheRow).where(CompStatsCacheRow.query_key == normalized_key)
            )
            session.commit()

    def get_cached_comp_stats(
        self,
        query_key: str,
        now: datetime | None = None,
    ) -> dict[ConditionTier, CompStats]:
        ref_now = now or datetime.now(UTC)
        normalized_key = " ".join(query_key.lower().split())
        with self._session() as session:
            stmt = select(CompStatsCacheRow).where(CompStatsCacheRow.query_key == normalized_key)
            rows = session.scalars(stmt).all()
            result: dict[ConditionTier, CompStats] = {}
            for row in rows:
                expires = _ensure_utc(row.expires_at)
                if expires is not None and expires > ref_now:
                    tier = ConditionTier(row.condition_tier)
                    result[tier] = CompStats.model_validate_json(row.stats_json)
            return result

    def save_cached_comp_stats(
        self,
        query_key: str,
        stats_by_condition: dict[ConditionTier, CompStats],
        ttl_hours: int = 24,
    ) -> None:
        normalized_key = " ".join(query_key.lower().split())
        now = datetime.now(UTC)
        expires = now + timedelta(hours=ttl_hours)
        with self._session() as session:
            for tier, stats in stats_by_condition.items():
                stmt = select(CompStatsCacheRow).where(
                    CompStatsCacheRow.query_key == normalized_key,
                    CompStatsCacheRow.condition_tier == tier.value,
                )
                existing = session.scalars(stmt).first()
                if existing is None:
                    session.add(
                        CompStatsCacheRow(
                            query_key=normalized_key,
                            condition_tier=tier.value,
                            stats_json=stats.model_dump_json(),
                            computed_at=now,
                            expires_at=expires,
                        )
                    )
                else:
                    existing.stats_json = stats.model_dump_json()
                    existing.computed_at = now
                    existing.expires_at = expires
            session.commit()

    def purge_expired_cache(self, now: datetime | None = None) -> int:
        """Delete stale cached comp statistics to stay compliant with short-TTL storage."""
        ref_now = now or datetime.now(UTC)
        with self._session() as session:
            stmt = delete(CompStatsCacheRow).where(CompStatsCacheRow.expires_at <= ref_now)
            result = session.execute(stmt)
            session.commit()
            rowcount = getattr(result, "rowcount", 0)
            return int(rowcount or 0)

    # ------------------------------------------------------------------
    # Alert deduplication & snoozing
    # ------------------------------------------------------------------

    def check_alert_eligibility(
        self,
        watch_id: int,
        ebay_item_id: str,
        current_price: float,
        alert_type: str,
        min_drop_pct: float = 8.0,
        now: datetime | None = None,
    ) -> tuple[bool, float | None]:
        """Return `(should_send, price_drop_pct)` honoring dedup, snooze, and >=8% price drops."""
        ref_now = now or datetime.now(UTC)
        with self._session() as session:
            stmt = select(AlertedItemRow).where(
                AlertedItemRow.watch_id == watch_id,
                AlertedItemRow.ebay_item_id == ebay_item_id,
            )
            existing = session.scalars(stmt).first()
            if existing is None:
                return True, None

            snoozed_until = _ensure_utc(existing.snoozed_until)
            if snoozed_until is not None and snoozed_until > ref_now:
                return False, None

            # Allow escalation from actionable auction alert -> urgent final-10m alert
            if existing.alert_type == "auction_ending" and alert_type == "auction_urgent":
                return True, None

            if existing.last_alerted_price > 0 and current_price < existing.last_alerted_price:
                drop_pct = (
                    (existing.last_alerted_price - current_price) / existing.last_alerted_price
                ) * 100.0
                if drop_pct >= min_drop_pct:
                    return True, round(drop_pct, 1)

            return False, None

    def record_alert(
        self,
        watch_id: int,
        ebay_item_id: str,
        price: float,
        alert_type: str,
    ) -> None:
        now = datetime.now(UTC)
        with self._session() as session:
            stmt = select(AlertedItemRow).where(
                AlertedItemRow.watch_id == watch_id,
                AlertedItemRow.ebay_item_id == ebay_item_id,
            )
            existing = session.scalars(stmt).first()
            if existing is None:
                session.add(
                    AlertedItemRow(
                        watch_id=watch_id,
                        ebay_item_id=ebay_item_id,
                        last_alerted_price=price,
                        alert_type=alert_type,
                        alerted_at=now,
                    )
                )
            else:
                existing.last_alerted_price = price
                existing.alert_type = alert_type
                existing.alerted_at = now
            session.commit()

    def snooze_item(self, watch_id: int, ebay_item_id: str, hours: int = 24) -> None:
        until = datetime.now(UTC) + timedelta(hours=hours)
        with self._session() as session:
            stmt = select(AlertedItemRow).where(
                AlertedItemRow.watch_id == watch_id,
                AlertedItemRow.ebay_item_id == ebay_item_id,
            )
            existing = session.scalars(stmt).first()
            if existing is None:
                session.add(
                    AlertedItemRow(
                        watch_id=watch_id,
                        ebay_item_id=ebay_item_id,
                        last_alerted_price=0.0,
                        alert_type="snoozed",
                        alerted_at=datetime.now(UTC),
                        snoozed_until=until,
                    )
                )
            else:
                existing.snoozed_until = until
            session.commit()

    # ------------------------------------------------------------------
    # Observe-to-end auction ledger (first-party compliant comp capture)
    # ------------------------------------------------------------------

    def upsert_observed_auction(
        self,
        watch_id: int,
        query_key: str,
        listing: Listing,
    ) -> None:
        if listing.item_end_date is None:
            return
        normalized_key = " ".join(query_key.lower().split())
        bid_price = listing.current_bid if listing.current_bid is not None else listing.price
        with self._session() as session:
            existing = session.get(ObservedAuctionRow, listing.item_id)
            if existing is None:
                session.add(
                    ObservedAuctionRow(
                        ebay_item_id=listing.item_id,
                        watch_id=watch_id,
                        query_key=normalized_key,
                        title=listing.title,
                        last_bid_price=bid_price,
                        shipping_cost=listing.shipping_cost,
                        bid_count=listing.bid_count,
                        condition_tier=listing.condition_tier.value,
                        local_pickup_only=listing.local_pickup_only,
                        item_web_url=listing.item_web_url,
                        item_end_date=listing.item_end_date,
                        finalized=False,
                    )
                )
            else:
                existing.last_bid_price = bid_price
                existing.shipping_cost = listing.shipping_cost
                existing.bid_count = listing.bid_count
                existing.item_end_date = listing.item_end_date
                existing.updated_at = datetime.now(UTC)
            session.commit()

    def list_pending_observed_auctions(
        self,
        within_minutes: int = 120,
        now: datetime | None = None,
    ) -> list[ObservedAuctionRow]:
        ref_now = now or datetime.now(UTC)
        cutoff = ref_now + timedelta(minutes=within_minutes)
        with self._session() as session:
            stmt = select(ObservedAuctionRow).where(
                ObservedAuctionRow.finalized.is_(False),
                ObservedAuctionRow.item_end_date <= cutoff,
            )
            return list(session.scalars(stmt).all())

    def finalize_ended_auctions(self, now: datetime | None = None) -> int:
        """Promote ended auctions with >= 1 bid into `sold_comps` (`source='observed'`)."""
        ref_now = now or datetime.now(UTC)
        promoted = 0
        with self._session() as session:
            stmt = select(ObservedAuctionRow).where(
                ObservedAuctionRow.finalized.is_(False),
                ObservedAuctionRow.item_end_date <= ref_now,
            )
            rows = session.scalars(stmt).all()
            for row in rows:
                row.finalized = True
                if row.bid_count >= 1 and row.last_bid_price > 0:
                    landed = (
                        row.last_bid_price
                        if row.local_pickup_only
                        else round(row.last_bid_price + row.shipping_cost, 2)
                    )
                    session.add(
                        SoldCompRow(
                            query_key=row.query_key,
                            title=row.title,
                            price=row.last_bid_price,
                            shipping_cost=row.shipping_cost,
                            landed_cost=landed,
                            condition_tier=row.condition_tier,
                            sold_date=_ensure_utc(row.item_end_date) or ref_now,
                            source="observed",
                            local_pickup_only=row.local_pickup_only,
                            item_url=row.item_web_url or None,
                        )
                    )
                    promoted += 1
            session.commit()
        return promoted

    # ------------------------------------------------------------------
    # API quota budget tracking
    # ------------------------------------------------------------------

    def increment_api_usage(self, endpoint_group: str = "browse", count: int = 1) -> int:
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        with self._session() as session:
            stmt = select(ApiUsageRow).where(
                ApiUsageRow.date_str == today,
                ApiUsageRow.endpoint_group == endpoint_group,
            )
            row = session.scalars(stmt).first()
            if row is None:
                row = ApiUsageRow(
                    date_str=today,
                    endpoint_group=endpoint_group,
                    call_count=count,
                )
                session.add(row)
            else:
                row.call_count += count
            session.commit()
            return row.call_count

    def get_daily_api_usage(self, endpoint_group: str = "browse") -> int:
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        with self._session() as session:
            stmt = select(ApiUsageRow).where(
                ApiUsageRow.date_str == today,
                ApiUsageRow.endpoint_group == endpoint_group,
            )
            row = session.scalars(stmt).first()
            return row.call_count if row is not None else 0

    # ------------------------------------------------------------------
    # Alert feedback & outcome logging (training data for future ML ranker)
    # ------------------------------------------------------------------

    def _row_to_feedback_record(self, row: AlertFeedbackRow) -> AlertFeedbackRecord:
        features = (
            DealFeatures.model_validate_json(row.features_json)
            if row.features_json and row.features_json != "{}"
            else None
        )
        return AlertFeedbackRecord(
            id=row.id,
            watch_id=row.watch_id,
            watch_query=row.watch_query,
            ebay_item_id=row.ebay_item_id,
            title=row.title,
            alert_type=row.alert_type,
            scorer_name=row.scorer_name,
            rule_score=row.rule_score,
            verdict=DealVerdict(row.verdict),
            landed_cost=row.landed_cost,
            median_price=row.median_price,
            target_price=row.target_price,
            discount_pct=row.discount_pct,
            features=features,
            feedback=FeedbackVote(row.feedback) if row.feedback else None,
            feedback_note=row.feedback_note,
            outcome=AlertOutcome(row.outcome) if row.outcome else None,
            created_at=_ensure_utc(row.created_at) or datetime.now(UTC),
            feedback_at=_ensure_utc(row.feedback_at),
            outcome_at=_ensure_utc(row.outcome_at),
        )

    def log_alert_event(self, event: AlertEvent) -> int:
        """Persist an emitted alert and its structured feature snapshot for future ML training."""
        deal = event.scored_deal
        features_json = deal.features.model_dump_json() if deal.features is not None else "{}"
        with self._session() as session:
            row = AlertFeedbackRow(
                watch_id=event.watch_id,
                watch_query=event.watch_query,
                ebay_item_id=deal.listing.item_id,
                title=deal.listing.title,
                alert_type=event.alert_type,
                scorer_name=deal.scorer_name,
                rule_score=deal.score,
                verdict=deal.verdict.value,
                landed_cost=deal.landed_cost,
                median_price=deal.median_price,
                target_price=deal.target_price,
                discount_pct=deal.discount_pct,
                features_json=features_json,
                created_at=datetime.now(UTC),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return row.id

    def record_alert_feedback(
        self,
        alert_log_id: int,
        vote: FeedbackVote,
        *,
        note: str | None = None,
    ) -> AlertFeedbackRecord | None:
        """Record Discord thumbs-up / thumbs-down feedback on a logged alert."""
        with self._session() as session:
            row = session.get(AlertFeedbackRow, alert_log_id)
            if row is None:
                return None
            row.feedback = vote.value
            if note is not None:
                row.feedback_note = note
            row.feedback_at = datetime.now(UTC)
            session.commit()
            session.refresh(row)
            return self._row_to_feedback_record(row)

    def record_alert_outcome(
        self,
        alert_log_id: int,
        outcome: AlertOutcome,
        *,
        note: str | None = None,
    ) -> AlertFeedbackRecord | None:
        """Record real-world outcome (`bought`, `passed`, `missed`, `bad_match`) on an alert."""
        with self._session() as session:
            row = session.get(AlertFeedbackRow, alert_log_id)
            if row is None:
                return None
            row.outcome = outcome.value
            if note is not None:
                row.feedback_note = note
            row.outcome_at = datetime.now(UTC)
            session.commit()
            session.refresh(row)
            return self._row_to_feedback_record(row)

    def get_alert_feedback(self, alert_log_id: int) -> AlertFeedbackRecord | None:
        with self._session() as session:
            row = session.get(AlertFeedbackRow, alert_log_id)
            return self._row_to_feedback_record(row) if row is not None else None

    def count_alert_feedback(self, *, labeled_only: bool = False) -> int:
        with self._session() as session:
            stmt = select(func.count(AlertFeedbackRow.id))
            if labeled_only:
                stmt = stmt.where(
                    AlertFeedbackRow.feedback.is_not(None) | AlertFeedbackRow.outcome.is_not(None)
                )
            return int(session.scalar(stmt) or 0)

    def list_alert_feedback(
        self,
        *,
        labeled_only: bool = False,
        limit: int = 500,
    ) -> list[AlertFeedbackRecord]:
        """List logged alert rows for analytics or exporting ML training data."""
        with self._session() as session:
            stmt = select(AlertFeedbackRow).order_by(AlertFeedbackRow.id.desc()).limit(limit)
            if labeled_only:
                stmt = stmt.where(
                    AlertFeedbackRow.feedback.is_not(None) | AlertFeedbackRow.outcome.is_not(None)
                )
            rows = session.scalars(stmt).all()
            return [self._row_to_feedback_record(r) for r in rows]
