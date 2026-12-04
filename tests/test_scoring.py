"""Tests for MAD outlier removal, recency weighting, deal scoring, and swappable DealRanker."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ebay_deal_finder.config import RulesConfig, Settings
from ebay_deal_finder.engine.normalizer import QueryNormalizer
from ebay_deal_finder.engine.scoring import (
    RuleBasedDealScorer,
    compute_comp_stats,
    remove_outliers_mad,
)
from ebay_deal_finder.models import (
    Category,
    CompStats,
    ConditionTier,
    ConfidenceLevel,
    DealVerdict,
    Listing,
    ScoredDeal,
    SearchSpec,
    SellerInfo,
    SoldComp,
)
from ebay_deal_finder.providers.ebay_browse import MockEbayBrowseClient
from ebay_deal_finder.providers.sold_comps import MockSoldCompsProvider
from ebay_deal_finder.service import DealFinderService
from ebay_deal_finder.storage.repository import DatabaseRepository


def test_mad_outlier_removal_and_iqr_fallback_when_mad_is_zero() -> None:
    prices = [95.0, 96.0, 98.0, 99.0, 100.0, 101.0, 102.0, 465.0, 12.0]
    kept, removed = remove_outliers_mad(prices)
    kept_vals = [prices[i] for i in kept]
    assert 465.0 not in kept_vals
    assert 12.0 not in kept_vals
    assert len(removed) == 2

    # When >50% of prices are identical, MAD == 0 -> falls back to 1.5x IQR
    flat_prices = [100.0, 100.0, 100.0, 100.0, 100.0, 350.0]
    kept_flat, removed_flat = remove_outliers_mad(flat_prices)
    assert 5 in removed_flat
    assert len(kept_flat) == 5


def test_recency_decay_weights_recent_sales_higher() -> None:
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    # 5 recent comps around $100, 5 older comps (90 days ago) around $140
    comps = [
        SoldComp(title="RAM", price=100.0, sold_date=now - timedelta(days=2)) for _ in range(5)
    ] + [SoldComp(title="RAM", price=140.0, sold_date=now - timedelta(days=90)) for _ in range(5)]
    stats = compute_comp_stats(comps, ConditionTier.USED, category=Category.PC_HARDWARE, now=now)
    assert stats is not None
    assert stats.confidence == ConfidenceLevel.HIGH
    # With 30-day half-life, 90-day comps have 1/8 weight, so weighted median stays near $100
    assert stats.p50 < 110.0


def test_low_confidence_falls_back_to_active_bin_floor() -> None:
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    sparse_comps = [
        SoldComp(title="Rare Item", price=200.0, sold_date=now - timedelta(days=5)),
        SoldComp(title="Rare Item", price=210.0, sold_date=now - timedelta(days=10)),
    ]
    active_bins = [180.0, 195.0, 205.0, 220.0, 240.0]
    stats = compute_comp_stats(
        sparse_comps,
        ConditionTier.USED,
        active_bin_prices=active_bins,
        now=now,
    )
    assert stats is not None
    assert stats.confidence == ConfidenceLevel.LOW
    assert stats.used_active_bin_fallback is True
    assert stats.note is not None
    assert "Limited sold history" in stats.note


def test_rule_based_scorer_verdicts_penalties_and_features() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")
    scorer = RuleBasedDealScorer(rules_config=RulesConfig())
    stats = {
        ConditionTier.USED: CompStats(
            condition_tier=ConditionTier.USED,
            sample_size=12,
            raw_sample_size=13,
            outliers_removed=1,
            p10=88.0,
            p15=90.0,
            p25=95.0,
            p50=100.0,
            p65=105.0,
            p75=110.0,
            confidence=ConfidenceLevel.HIGH,
            half_life_days=30.0,
        )
    }

    steal = Listing(
        item_id="s1",
        title="G.SKILL 32GB DDR5 6000 CL30 RAM",
        price=68.0,
        shipping_cost=5.0,
        returns_accepted=True,
        seller=SellerInfo(username="trusted", feedback_percentage=99.8, feedback_score=500),
    )
    scored_steal = scorer.score_listing(steal, spec, stats)
    assert scored_steal is not None
    assert scored_steal.verdict == DealVerdict.STEAL
    assert scored_steal.landed_cost == 73.0
    assert scored_steal.discount_pct == 27.0
    assert scored_steal.features is not None
    assert scored_steal.features.discount_pct == 27.0
    assert "base_discount_score" in scored_steal.applied_rules

    risky = Listing(
        item_id="r1",
        title="32GB DDR5 6000 CL30 RAM cracked heatsink untested",
        price=80.0,
        shipping_cost=5.0,
        returns_accepted=False,
        seller=SellerInfo(username="newbie", feedback_percentage=92.0, feedback_score=4),
    )
    scored_risky = scorer.score_listing(risky, spec, stats)
    assert scored_risky is not None
    assert scored_risky.risk_penalty > 30.0
    assert len(scored_risky.warnings) >= 4
    assert scored_risky.score < scored_steal.score


def test_local_pickup_radius_penalty_and_manual_max_override() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("NA Miata hardtops")
    scorer = RuleBasedDealScorer()
    stats = {
        ConditionTier.USED: CompStats(
            condition_tier=ConditionTier.USED,
            sample_size=10,
            raw_sample_size=10,
            outliers_removed=0,
            p10=1600.0,
            p15=1650.0,
            p25=1700.0,
            p50=1800.0,
            p65=1850.0,
            p75=1900.0,
            confidence=ConfidenceLevel.HIGH,
            half_life_days=90.0,
        )
    }

    far_hardtop = Listing(
        item_id="h1",
        title="NA Miata OEM Hardtop Red",
        price=1500.0,
        local_pickup_only=True,
        distance_miles=120.0,
    )
    scored_far = scorer.score_listing(far_hardtop, spec, stats, radius_miles=20)
    assert scored_far is not None
    assert scored_far.is_local_pickup_within_radius is False
    assert any("120 mi away > 20 mi radius" in w for w in scored_far.warnings)

    # Manual target override works even when sold stats are absent
    scored_manual = scorer.score_listing(
        far_hardtop, spec, {}, radius_miles=150, manual_max_landed=1550.0
    )
    assert scored_manual is not None
    assert scored_manual.verdict == DealVerdict.GOOD_DEAL
    assert scored_manual.is_local_pickup_within_radius is True


async def test_swappable_custom_deal_ranker_protocol() -> None:
    """Verify a custom ML-style DealRanker plugs cleanly into DealFinderService."""

    class StubLearnedRanker:
        name = "stub_lgbm_v1"

        def __init__(self) -> None:
            self._base = RuleBasedDealScorer()

        def score_listing(
            self,
            listing: Listing,
            spec: SearchSpec,
            stats_by_condition: dict[ConditionTier, CompStats],
            similarity_score: float = 1.0,
            radius_miles: int = 20,
            manual_max_landed: float | None = None,
            now: datetime | None = None,
        ) -> ScoredDeal | None:
            scored = self._base.score_listing(
                listing,
                spec,
                stats_by_condition,
                similarity_score=similarity_score,
                radius_miles=radius_miles,
                manual_max_landed=manual_max_landed,
                now=now,
            )
            if scored is None:
                return None
            return scored.model_copy(update={"scorer_name": self.name, "score": 77.7})

        def rank_deals(self, deals: list[ScoredDeal]) -> list[ScoredDeal]:
            return sorted(deals, key=lambda d: d.landed_cost)

    repo = DatabaseRepository(":memory:")
    repo.init_db()
    service = DealFinderService(
        settings=Settings(mock_mode=True),
        repo=repo,
        browse_provider=MockEbayBrowseClient(),
        sold_provider=MockSoldCompsProvider(),
        ranker=StubLearnedRanker(),
    )
    report = await service.check_query("32GB DDR5 6000 CL30 RAM")
    assert report.scored_deals
    assert all(d.scorer_name == "stub_lgbm_v1" for d in report.scored_deals)
    assert all(d.score == 77.7 for d in report.scored_deals)
    repo.close()
