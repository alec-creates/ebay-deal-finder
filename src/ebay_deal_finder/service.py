"""High-level DealFinderService orchestrating rules pipelines, providers, ranking, and logging."""

from __future__ import annotations

import contextlib
import logging
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ebay_deal_finder.config import RulesConfig, Settings
from ebay_deal_finder.engine.advisor import MarketAdvisor
from ebay_deal_finder.engine.filtering import CompFilter
from ebay_deal_finder.engine.normalizer import QueryNormalizer
from ebay_deal_finder.engine.rules import AlertTriggerContext, AlertTriggerPipeline
from ebay_deal_finder.engine.scoring import DealRanker, RuleBasedDealScorer, compute_comp_stats
from ebay_deal_finder.models import (
    AlertEvent,
    AuctionStage,
    CheckReport,
    CompStats,
    ConditionTier,
    Listing,
    PricingMode,
    SearchSpec,
    SoldComp,
    WatchConfig,
    WatchPriority,
)
from ebay_deal_finder.providers.ebay_browse import (
    EbayBrowseClient,
    EbayBrowseProvider,
    MockEbayBrowseClient,
)
from ebay_deal_finder.providers.sold_comps import (
    CompositeSoldCompsProvider,
    ManualImportSoldCompsProvider,
    MockSoldCompsProvider,
    ObserveToEndSoldCompsProvider,
    SoldCompsProvider,
    ThirdPartyHttpSoldCompsProvider,
)
from ebay_deal_finder.storage.repository import DatabaseRepository

logger = logging.getLogger(__name__)


class DealFinderService:
    """Application service coordinating on-demand checks, watch sweeps, and feedback logging.

    Accepts any `DealRanker` implementation so the default pure-rules scorer can
    later be swapped for a locally trained ML model with zero changes here.
    """

    def __init__(
        self,
        *,
        settings: Settings,
        repo: DatabaseRepository,
        browse_provider: EbayBrowseProvider,
        sold_provider: SoldCompsProvider,
        ranker: DealRanker | None = None,
        rules_config: RulesConfig | None = None,
        trigger_pipeline: AlertTriggerPipeline | None = None,
    ) -> None:
        self.settings = settings.model_copy(deep=True)
        self.repo = repo
        self.browse_provider = browse_provider
        self.sold_provider = sold_provider
        self._explicit_rules_config = rules_config is not None
        self._custom_ranker = ranker is not None
        self._apply_persisted_settings()
        self.rules_config = rules_config or self.settings.build_rules_config()
        self.normalizer = QueryNormalizer(rules_config=self.rules_config)
        self.comp_filter = CompFilter(rules_config=self.rules_config)
        self.ranker: DealRanker = ranker or RuleBasedDealScorer(rules_config=self.rules_config)
        self.trigger_pipeline = trigger_pipeline or AlertTriggerPipeline()
        self.advisor = MarketAdvisor()
        self.manual_importer = ManualImportSoldCompsProvider(repo)

    def _apply_persisted_settings(self) -> None:
        """Overlay persisted key-value runtime settings from SQLite onto `self.settings`."""
        try:
            stored = self.repo.get_all_settings()
        except Exception:
            return
        if not stored:
            return

        def _parse_bool(val: str) -> bool:
            return val.strip().lower() in {"1", "true", "yes", "on"}

        if "zip_code" in stored:
            self.settings.default_zip_code = stored["zip_code"]
        if "radius_miles" in stored:
            with contextlib.suppress(ValueError):
                self.settings.default_radius_miles = int(stored["radius_miles"])
        if "timezone" in stored:
            self.settings.timezone = stored["timezone"]
        if "quiet_hours_enabled" in stored:
            self.settings.quiet_hours_enabled = _parse_bool(stored["quiet_hours_enabled"])
        if "quiet_hours_start" in stored:
            with contextlib.suppress(ValueError):
                self.settings.quiet_hours_start = int(stored["quiet_hours_start"])
        if "quiet_hours_end" in stored:
            with contextlib.suppress(ValueError):
                self.settings.quiet_hours_end = int(stored["quiet_hours_end"])
        if "quiet_hours_bypass_steals" in stored:
            self.settings.quiet_hours_bypass_steals = _parse_bool(
                stored["quiet_hours_bypass_steals"]
            )
        if "quiet_hours_bypass_urgent_auctions" in stored:
            self.settings.quiet_hours_bypass_urgent_auctions = _parse_bool(
                stored["quiet_hours_bypass_urgent_auctions"]
            )
        for key, attr in (
            ("rule_steal_discount_pct", "rule_steal_discount_pct"),
            ("rule_good_deal_discount_pct", "rule_good_deal_discount_pct"),
            ("rule_min_similarity", "rule_min_similarity"),
            ("rule_min_seller_feedback_pct", "rule_min_seller_feedback_pct"),
            ("realert_min_price_drop_pct", "realert_min_price_drop_pct"),
        ):
            if key in stored:
                with contextlib.suppress(ValueError):
                    setattr(self.settings, attr, float(stored[key]))
        if "rule_min_seller_feedback_score" in stored:
            with contextlib.suppress(ValueError):
                self.settings.rule_min_seller_feedback_score = int(
                    stored["rule_min_seller_feedback_score"]
                )

    def _rebuild_rule_pipelines(self) -> None:
        """Rebuild rule pipelines when thresholds change at runtime."""
        if not self._explicit_rules_config:
            self.rules_config = self.settings.build_rules_config()
            self.normalizer = QueryNormalizer(rules_config=self.rules_config)
            self.comp_filter = CompFilter(rules_config=self.rules_config)
            if not self._custom_ranker:
                self.ranker = RuleBasedDealScorer(rules_config=self.rules_config)

    def get_location(self) -> tuple[str, int]:
        """Return effective `(zip_code, radius_miles)` from DB or `.env` defaults."""
        return self.repo.get_location_defaults(
            fallback_zip=self.settings.default_zip_code,
            fallback_radius=self.settings.default_radius_miles,
        )

    def update_location(self, zip_code: str, radius_miles: int) -> tuple[str, int]:
        """Persist updated ZIP code and pickup radius at runtime."""
        self.repo.set_location_defaults(zip_code, radius_miles)
        self.settings.default_zip_code = zip_code
        self.settings.default_radius_miles = radius_miles
        return zip_code, radius_miles

    def update_runtime_settings(
        self,
        *,
        zip_code: str | None = None,
        radius_miles: int | None = None,
        timezone: str | None = None,
        quiet_hours_enabled: bool | None = None,
        quiet_hours_start: int | None = None,
        quiet_hours_end: int | None = None,
        quiet_hours_bypass_steals: bool | None = None,
        quiet_hours_bypass_urgent_auctions: bool | None = None,
        rule_steal_discount_pct: float | None = None,
        rule_good_deal_discount_pct: float | None = None,
        rule_min_similarity: float | None = None,
        rule_min_seller_feedback_pct: float | None = None,
        rule_min_seller_feedback_score: int | None = None,
        realert_min_price_drop_pct: float | None = None,
    ) -> None:
        """Persist runtime settings to SQLite and apply immediately to the live engine."""
        updates: dict[str, str] = {}
        if zip_code is not None:
            updates["zip_code"] = zip_code
            self.settings.default_zip_code = zip_code
        if radius_miles is not None:
            updates["radius_miles"] = str(radius_miles)
            self.settings.default_radius_miles = radius_miles
        if timezone is not None:
            ZoneInfo(timezone)  # validate IANA timezone name
            updates["timezone"] = timezone
            self.settings.timezone = timezone
        if quiet_hours_enabled is not None:
            updates["quiet_hours_enabled"] = "true" if quiet_hours_enabled else "false"
            self.settings.quiet_hours_enabled = quiet_hours_enabled
        if quiet_hours_start is not None:
            updates["quiet_hours_start"] = str(quiet_hours_start)
            self.settings.quiet_hours_start = quiet_hours_start
        if quiet_hours_end is not None:
            updates["quiet_hours_end"] = str(quiet_hours_end)
            self.settings.quiet_hours_end = quiet_hours_end
        if quiet_hours_bypass_steals is not None:
            updates["quiet_hours_bypass_steals"] = "true" if quiet_hours_bypass_steals else "false"
            self.settings.quiet_hours_bypass_steals = quiet_hours_bypass_steals
        if quiet_hours_bypass_urgent_auctions is not None:
            updates["quiet_hours_bypass_urgent_auctions"] = (
                "true" if quiet_hours_bypass_urgent_auctions else "false"
            )
            self.settings.quiet_hours_bypass_urgent_auctions = quiet_hours_bypass_urgent_auctions
        if rule_steal_discount_pct is not None:
            updates["rule_steal_discount_pct"] = str(rule_steal_discount_pct)
            self.settings.rule_steal_discount_pct = rule_steal_discount_pct
        if rule_good_deal_discount_pct is not None:
            updates["rule_good_deal_discount_pct"] = str(rule_good_deal_discount_pct)
            self.settings.rule_good_deal_discount_pct = rule_good_deal_discount_pct
        if rule_min_similarity is not None:
            updates["rule_min_similarity"] = str(rule_min_similarity)
            self.settings.rule_min_similarity = rule_min_similarity
        if rule_min_seller_feedback_pct is not None:
            updates["rule_min_seller_feedback_pct"] = str(rule_min_seller_feedback_pct)
            self.settings.rule_min_seller_feedback_pct = rule_min_seller_feedback_pct
        if rule_min_seller_feedback_score is not None:
            updates["rule_min_seller_feedback_score"] = str(rule_min_seller_feedback_score)
            self.settings.rule_min_seller_feedback_score = rule_min_seller_feedback_score
        if realert_min_price_drop_pct is not None:
            updates["realert_min_price_drop_pct"] = str(realert_min_price_drop_pct)
            self.settings.realert_min_price_drop_pct = realert_min_price_drop_pct

        self.repo.set_settings(updates)
        self._rebuild_rule_pipelines()

    def is_quiet_hours(self, now: datetime | None = None) -> bool:
        """Check whether current local time falls inside configured quiet hours."""
        if not self.settings.quiet_hours_enabled:
            return False
        ref_now = now or datetime.now(UTC)
        local_dt = ref_now.astimezone(ZoneInfo(self.settings.timezone))
        hour = local_dt.hour
        start = self.settings.quiet_hours_start
        end = self.settings.quiet_hours_end
        if start == end:
            return False
        if start > end:
            return hour >= start or hour < end
        return start <= hour < end

    async def _compute_stats(
        self,
        spec: SearchSpec,
        active_listings: list[Listing],
        extra_excludes: list[str] | None = None,
        use_cache: bool = True,
        filtered_comps: list[SoldComp] | None = None,
    ) -> dict[ConditionTier, CompStats]:
        if use_cache:
            cached = self.repo.get_cached_comp_stats(spec.query_key)
            if cached:
                return cached

        if filtered_comps is None:
            raw_comps = await self.sold_provider.get_sold_comps(spec, limit=80)
            filtered_comps = self.comp_filter.filter_comps(
                raw_comps, spec, extra_excludes=extra_excludes
            )

        active_bins_by_tier: dict[ConditionTier, list[float]] = {}
        for item in active_listings:
            if item.has_buy_it_now:
                active_bins_by_tier.setdefault(item.condition_tier, []).append(item.landed_cost)

        stats_by_condition: dict[ConditionTier, CompStats] = {}
        for tier in ConditionTier:
            stats = compute_comp_stats(
                comps=filtered_comps,
                condition_tier=tier,
                category=spec.category,
                active_bin_prices=active_bins_by_tier.get(tier),
                rules_config=self.rules_config,
            )
            if stats is not None:
                stats_by_condition[tier] = stats

        if stats_by_condition and use_cache:
            self.repo.save_cached_comp_stats(
                spec.query_key,
                stats_by_condition,
                ttl_hours=self.settings.sold_comps_cache_ttl_hours,
            )
        return stats_by_condition

    async def check_query(
        self,
        raw_query: str,
        *,
        zip_code: str | None = None,
        radius_miles: int | None = None,
        allowed_conditions: list[ConditionTier] | None = None,
        manual_max_landed: float | None = None,
        extra_excludes: list[str] | None = None,
        use_cache: bool = False,
    ) -> CheckReport:
        """Run a full on-demand `/check` analysis through the ordered rules pipeline."""
        default_zip, default_radius = self.get_location()
        eff_zip = zip_code or default_zip
        eff_radius = radius_miles if radius_miles is not None else default_radius

        spec = self.normalizer.normalize(raw_query)
        raw_listings = await self.browse_provider.search_items(
            spec,
            zip_code=eff_zip,
            buying_filter="ALL",
            limit=50,
        )
        filtered_pairs = self.comp_filter.filter_listings(
            raw_listings,
            spec,
            extra_excludes=extra_excludes,
            allowed_conditions=allowed_conditions,
        )
        active_listings = [listing for listing, _ in filtered_pairs]

        raw_comps = await self.sold_provider.get_sold_comps(spec, limit=80)
        filtered_comps = self.comp_filter.filter_comps(
            raw_comps, spec, extra_excludes=extra_excludes
        )

        stats_by_condition = await self._compute_stats(
            spec,
            active_listings,
            extra_excludes=extra_excludes,
            use_cache=use_cache,
            filtered_comps=filtered_comps,
        )

        scored_deals = []
        for listing, sim in filtered_pairs:
            scored = self.ranker.score_listing(
                listing=listing,
                spec=spec,
                stats_by_condition=stats_by_condition,
                similarity_score=sim,
                radius_miles=eff_radius,
                manual_max_landed=manual_max_landed,
            )
            if scored is not None:
                scored_deals.append(scored)

        scored_deals = self.ranker.rank_deals(scored_deals)

        price_high_tip = self.advisor.build_price_high_tip(scored_deals, stats_by_condition)
        alternatives = self.advisor.suggest_alternatives(spec)
        external_links = self.advisor.build_external_links(
            spec,
            zip_code=eff_zip,
            radius_miles=eff_radius,
        )
        sorted_comps = sorted(filtered_comps, key=lambda c: c.sold_date)

        return CheckReport(
            spec=spec,
            zip_code=eff_zip,
            radius_miles=eff_radius,
            comp_stats_by_condition=stats_by_condition,
            sold_comps=sorted_comps,
            scored_deals=scored_deals,
            price_high_tip=price_high_tip,
            alternatives=alternatives,
            external_links=external_links,
            providers_used=[self.browse_provider.name, self.sold_provider.name],
        )

    async def create_watch(
        self,
        raw_query: str,
        *,
        priority: WatchPriority = WatchPriority.NORMAL,
        manual_max_landed: float | None = None,
        condition_tiers: list[ConditionTier] | None = None,
        zip_code: str | None = None,
        radius_miles: int | None = None,
        extra_excludes: list[str] | None = None,
        channel_id: int | None = None,
    ) -> WatchConfig:
        """Normalize a query and persist a new active watchlist entry."""
        default_zip, default_radius = self.get_location()
        spec = self.normalizer.normalize(raw_query)
        merged_excludes = sorted(
            set(
                spec.exclude_keywords
                + [e.strip().lower() for e in (extra_excludes or []) if e.strip()]
            )
        )
        tiers = (
            condition_tiers
            if condition_tiers
            else [
                ConditionTier.NEW,
                ConditionTier.OPEN_BOX_REFURB,
                ConditionTier.USED,
            ]
        )
        watch = WatchConfig(
            raw_query=raw_query.strip(),
            spec=spec,
            include_keywords=spec.include_keywords,
            exclude_keywords=merged_excludes,
            condition_tiers=tiers,
            zip_code=zip_code or default_zip,
            radius_miles=radius_miles if radius_miles is not None else default_radius,
            pricing_mode=(
                PricingMode.MANUAL_MAX_LANDED
                if manual_max_landed is not None
                else PricingMode.AUTO_PERCENTILE
            ),
            manual_max_landed=manual_max_landed,
            priority=priority,
            channel_id=channel_id or self.settings.discord_alert_channel_id,
        )
        return self.repo.create_watch(watch)

    def _build_and_log_alert(
        self,
        *,
        watch: WatchConfig,
        scored: object,
        alert_type: str,
        drop_pct: float | None,
        passed_rules: list[str],
        links: list[object],
    ) -> AlertEvent:
        from ebay_deal_finder.models import ExternalLink, ScoredDeal

        assert watch.id is not None
        assert isinstance(scored, ScoredDeal)
        typed_links = [link for link in links if isinstance(link, ExternalLink)]
        event = AlertEvent(
            watch_id=watch.id,
            watch_query=watch.raw_query,
            scored_deal=scored,
            alert_type=alert_type,
            price_drop_pct=drop_pct,
            external_links=typed_links[:3],
            triggered_rules=passed_rules,
        )
        self.repo.record_alert(
            watch_id=watch.id,
            ebay_item_id=scored.listing.item_id,
            price=scored.landed_cost,
            alert_type=alert_type,
        )
        log_id = self.repo.log_alert_event(event)
        return event.model_copy(update={"alert_log_id": log_id})

    async def poll_watch_bin(
        self,
        watch: WatchConfig,
        *,
        now: datetime | None = None,
    ) -> list[AlertEvent]:
        """Sweep newly listed Buy It Now items for a watch and emit logged, deduped alerts."""
        if watch.id is None or not watch.active:
            return []

        raw_listings = await self.browse_provider.search_items(
            watch.spec,
            zip_code=watch.zip_code,
            buying_filter="FIXED_PRICE",
            sort="newlyListed",
            limit=50,
            since_watermark=watch.last_bin_watermark,
        )
        filtered = self.comp_filter.filter_listings(
            raw_listings,
            watch.spec,
            extra_excludes=watch.exclude_keywords,
            allowed_conditions=watch.condition_tiers,
        )
        active_listings = [listing for listing, _ in filtered]
        stats = await self._compute_stats(
            watch.spec,
            active_listings,
            extra_excludes=watch.exclude_keywords,
            use_cache=True,
        )

        alerts: list[AlertEvent] = []
        newest_creation: datetime | None = watch.last_bin_watermark
        links = self.advisor.build_external_links(
            watch.spec, zip_code=watch.zip_code, radius_miles=watch.radius_miles
        )
        quiet = self.is_quiet_hours(now)

        for listing, sim in filtered:
            if listing.item_creation_date is not None and (
                newest_creation is None or listing.item_creation_date > newest_creation
            ):
                newest_creation = listing.item_creation_date

            scored = self.ranker.score_listing(
                listing=listing,
                spec=watch.spec,
                stats_by_condition=stats,
                similarity_score=sim,
                radius_miles=watch.radius_miles,
                manual_max_landed=watch.manual_max_landed,
                now=now,
            )
            if scored is None:
                continue

            decision = self.trigger_pipeline.evaluate(
                AlertTriggerContext(
                    scored_deal=scored,
                    alert_type="bin_deal",
                    is_quiet_hours=quiet,
                    bypass_quiet_for_steals=self.settings.quiet_hours_bypass_steals,
                    bypass_quiet_for_urgent_auctions=self.settings.quiet_hours_bypass_urgent_auctions,
                )
            )
            if not decision.should_trigger:
                continue

            eligible, drop_pct = self.repo.check_alert_eligibility(
                watch_id=watch.id,
                ebay_item_id=listing.item_id,
                current_price=scored.landed_cost,
                alert_type="bin_deal",
                min_drop_pct=self.settings.realert_min_price_drop_pct,
                now=now,
            )
            if not eligible:
                continue

            alerts.append(
                self._build_and_log_alert(
                    watch=watch,
                    scored=scored,
                    alert_type="bin_deal",
                    drop_pct=drop_pct,
                    passed_rules=decision.passed_rules,
                    links=list(links),
                )
            )

        self.repo.update_watch_poll_state(watch.id, watermark=newest_creation, polled_at=now)
        return alerts

    async def poll_watch_auctions(
        self,
        watch: WatchConfig,
        *,
        now: datetime | None = None,
    ) -> list[AlertEvent]:
        """Discover ending-soon auctions, queue fast-poll candidates, and emit logged alerts."""
        if watch.id is None or not watch.active:
            return []

        raw_listings = await self.browse_provider.search_items(
            watch.spec,
            zip_code=watch.zip_code,
            buying_filter="AUCTION",
            sort="endingSoonest",
            limit=50,
        )
        filtered = self.comp_filter.filter_listings(
            raw_listings,
            watch.spec,
            extra_excludes=watch.exclude_keywords,
            allowed_conditions=watch.condition_tiers,
        )
        active_listings = [listing for listing, _ in filtered]
        stats = await self._compute_stats(
            watch.spec,
            active_listings,
            extra_excludes=watch.exclude_keywords,
            use_cache=True,
        )

        alerts: list[AlertEvent] = []
        links = self.advisor.build_external_links(
            watch.spec, zip_code=watch.zip_code, radius_miles=watch.radius_miles
        )
        quiet = self.is_quiet_hours(now)

        for listing, sim in filtered:
            scored = self.ranker.score_listing(
                listing=listing,
                spec=watch.spec,
                stats_by_condition=stats,
                similarity_score=sim,
                radius_miles=watch.radius_miles,
                manual_max_landed=watch.manual_max_landed,
                now=now,
            )
            if scored is None or scored.auction_eval is None:
                continue

            stage = scored.auction_eval.stage
            if stage in {
                AuctionStage.FAST_POLL,
                AuctionStage.ACTIONABLE_ALERT,
                AuctionStage.URGENT_ALERT,
            }:
                self.repo.upsert_observed_auction(watch.id, watch.spec.query_key, listing)

            alert_type = (
                "auction_urgent" if stage == AuctionStage.URGENT_ALERT else "auction_ending"
            )
            decision = self.trigger_pipeline.evaluate(
                AlertTriggerContext(
                    scored_deal=scored,
                    alert_type=alert_type,
                    is_quiet_hours=quiet,
                    bypass_quiet_for_steals=self.settings.quiet_hours_bypass_steals,
                    bypass_quiet_for_urgent_auctions=self.settings.quiet_hours_bypass_urgent_auctions,
                )
            )
            if not decision.should_trigger:
                continue

            eligible, drop_pct = self.repo.check_alert_eligibility(
                watch_id=watch.id,
                ebay_item_id=listing.item_id,
                current_price=scored.landed_cost,
                alert_type=alert_type,
                min_drop_pct=self.settings.realert_min_price_drop_pct,
                now=now,
            )
            if not eligible:
                continue

            alerts.append(
                self._build_and_log_alert(
                    watch=watch,
                    scored=scored,
                    alert_type=alert_type,
                    drop_pct=drop_pct,
                    passed_rules=decision.passed_rules,
                    links=list(links),
                )
            )

        return alerts

    async def refresh_fast_poll_auctions(
        self,
        *,
        now: datetime | None = None,
    ) -> list[AlertEvent]:
        """Refresh queued ending auctions via Browse `COMPACT` and promote ended ones to comps."""
        ref_now = now or datetime.now(UTC)
        self.repo.finalize_ended_auctions(now=ref_now)
        pending = self.repo.list_pending_observed_auctions(within_minutes=120, now=ref_now)
        alerts: list[AlertEvent] = []
        quiet = self.is_quiet_hours(ref_now)

        for row in pending:
            watch = self.repo.get_watch(row.watch_id)
            if watch is None or not watch.active or watch.id is None:
                continue

            refreshed = await self.browse_provider.get_item_compact(
                row.ebay_item_id,
                zip_code=watch.zip_code,
            )
            if refreshed is None:
                continue

            self.repo.upsert_observed_auction(watch.id, watch.spec.query_key, refreshed)
            stats = await self._compute_stats(
                watch.spec,
                [refreshed],
                extra_excludes=watch.exclude_keywords,
                use_cache=True,
            )
            scored = self.ranker.score_listing(
                listing=refreshed,
                spec=watch.spec,
                stats_by_condition=stats,
                similarity_score=self.comp_filter.similarity_score(refreshed.title, watch.spec),
                radius_miles=watch.radius_miles,
                manual_max_landed=watch.manual_max_landed,
                now=ref_now,
            )
            if scored is None or scored.auction_eval is None:
                continue

            alert_type = (
                "auction_urgent"
                if scored.auction_eval.stage == AuctionStage.URGENT_ALERT
                else "auction_ending"
            )
            decision = self.trigger_pipeline.evaluate(
                AlertTriggerContext(
                    scored_deal=scored,
                    alert_type=alert_type,
                    is_quiet_hours=quiet,
                    bypass_quiet_for_steals=self.settings.quiet_hours_bypass_steals,
                    bypass_quiet_for_urgent_auctions=self.settings.quiet_hours_bypass_urgent_auctions,
                )
            )
            if not decision.should_trigger:
                continue

            eligible, drop_pct = self.repo.check_alert_eligibility(
                watch_id=watch.id,
                ebay_item_id=refreshed.item_id,
                current_price=scored.landed_cost,
                alert_type=alert_type,
                min_drop_pct=self.settings.realert_min_price_drop_pct,
                now=ref_now,
            )
            if not eligible:
                continue

            links = self.advisor.build_external_links(
                watch.spec, zip_code=watch.zip_code, radius_miles=watch.radius_miles
            )
            alerts.append(
                self._build_and_log_alert(
                    watch=watch,
                    scored=scored,
                    alert_type=alert_type,
                    drop_pct=drop_pct,
                    passed_rules=decision.passed_rules,
                    links=list(links),
                )
            )

        return alerts


def build_service(
    settings: Settings,
    *,
    force_mock: bool = False,
    ranker: DealRanker | None = None,
) -> DealFinderService:
    """Construct a wired `DealFinderService` from runtime `Settings`."""
    use_mock = force_mock or settings.mock_mode
    repo = DatabaseRepository(settings.database_path)
    repo.init_db()

    browse_provider: EbayBrowseProvider
    if use_mock or not settings.has_ebay_credentials:
        if not use_mock and not settings.has_ebay_credentials:
            logger.warning(
                "eBay credentials not configured; falling back to MockEbayBrowseClient fixtures."
            )
        browse_provider = MockEbayBrowseClient()
    else:
        browse_provider = EbayBrowseClient(settings=settings, repo=repo)

    manual_provider = ManualImportSoldCompsProvider(repo)
    observe_provider = ObserveToEndSoldCompsProvider(repo)
    third_party_provider = ThirdPartyHttpSoldCompsProvider(
        api_url=settings.sold_comps_api_url,
        api_key=settings.sold_comps_api_key,
    )
    mock_sold_provider = MockSoldCompsProvider()

    sold_provider: SoldCompsProvider
    if use_mock or settings.sold_comps_provider == "mock":
        sold_provider = CompositeSoldCompsProvider(
            [manual_provider, observe_provider, mock_sold_provider]
        )
    elif settings.sold_comps_provider == "manual":
        sold_provider = manual_provider
    elif settings.sold_comps_provider == "observe":
        sold_provider = observe_provider
    elif settings.sold_comps_provider == "third_party":
        sold_provider = third_party_provider
    else:
        providers: list[SoldCompsProvider] = [manual_provider, observe_provider]
        if third_party_provider.configured:
            providers.append(third_party_provider)
        elif not settings.has_ebay_credentials:
            providers.append(mock_sold_provider)
        sold_provider = CompositeSoldCompsProvider(providers)

    return DealFinderService(
        settings=settings,
        repo=repo,
        browse_provider=browse_provider,
        sold_provider=sold_provider,
        ranker=ranker,
    )
