"""Landed-cost deal scoring, MAD outlier removal, ordered scoring rules, and DealRanker Protocol.

The `DealRanker` protocol decouples the scoring/ranking strategy from the bot and
scheduler so `RuleBasedDealScorer` can be swapped cleanly for a locally trained
ML model (e.g., LightGBM / scikit-learn / PyTorch) once sufficient labeled alerts
accumulate in SQLite.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from ebay_deal_finder.config import RulesConfig
from ebay_deal_finder.engine.auction import evaluate_auction
from ebay_deal_finder.models import (
    Category,
    CompStats,
    ConditionTier,
    ConfidenceLevel,
    DealFeatures,
    DealVerdict,
    Listing,
    RuleContribution,
    ScoredDeal,
    SearchSpec,
    SoldComp,
)

_DAMAGE_CUES = (
    "cracked",
    "untested",
    "as-is",
    "as is",
    "read desc",
    "read description",
    "broken",
    "missing",
    "chipped",
    "torn",
    "ripped",
    "stained",
    "damaged",
    "for parts",
)

_CONDITION_RANK: dict[ConditionTier, int] = {
    ConditionTier.FOR_PARTS: 0,
    ConditionTier.USED: 1,
    ConditionTier.OPEN_BOX_REFURB: 2,
    ConditionTier.NEW: 3,
}


def half_life_for_category(category: Category, rules_config: RulesConfig | None = None) -> float:
    """Return recency decay half-life in days for a given product category."""
    cfg = rules_config or RulesConfig()
    mapping = {
        Category.PC_HARDWARE: cfg.half_life_pc_hardware_days,
        Category.APPAREL: cfg.half_life_apparel_days,
        Category.GENERAL: cfg.half_life_general_days,
        Category.AUTO_PARTS: cfg.half_life_auto_parts_days,
    }
    return mapping.get(category, cfg.half_life_general_days)


def _linear_percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def remove_outliers_mad(values: list[float], threshold: float = 3.5) -> tuple[list[int], list[int]]:
    """Identify outliers using MAD-based Modified Z-score with 1.5x IQR fallback.

    Returns `(kept_indices, removed_indices)` preserving original ordering.
    """
    n = len(values)
    if n < 4:
        return list(range(n)), []

    med = statistics.median(values)
    abs_devs = [abs(x - med) for x in values]
    mad = statistics.median(abs_devs)

    kept: list[int] = []
    removed: list[int] = []

    if mad > 0:
        for idx, val in enumerate(values):
            mod_z = abs(0.6745 * (val - med) / mad)
            if mod_z > threshold:
                removed.append(idx)
            else:
                kept.append(idx)
    else:
        sorted_vals = sorted(values)
        q1 = _linear_percentile(sorted_vals, 0.25)
        q3 = _linear_percentile(sorted_vals, 0.75)
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        for idx, val in enumerate(values):
            if val < lower or val > upper:
                removed.append(idx)
            else:
                kept.append(idx)

    if not kept:
        return list(range(n)), []
    return kept, removed


def weighted_percentile(values: list[float], weights: list[float], pct: float) -> float:
    """Compute a weighted percentile (`pct` in [0.0, 1.0]) over positive weights."""
    if not values:
        return 0.0
    if len(values) == 1:
        return round(values[0], 2)

    pairs = sorted(zip(values, weights, strict=True), key=lambda pair: pair[0])
    total_weight = sum(w for _, w in pairs)
    if total_weight <= 0:
        return round(_linear_percentile([v for v, _ in pairs], pct), 2)

    target = pct * total_weight
    cumulative = 0.0
    prev_val = pairs[0][0]
    prev_cum = 0.0

    for val, w in pairs:
        midpoint = cumulative + w / 2.0
        if midpoint >= target:
            if cumulative == 0.0:
                return round(val, 2)
            span = midpoint - prev_cum
            if span <= 0:
                return round(val, 2)
            ratio = (target - prev_cum) / span
            return round(prev_val + ratio * (val - prev_val), 2)
        prev_val = val
        prev_cum = midpoint
        cumulative += w

    return round(pairs[-1][0], 2)


def compute_comp_stats(
    comps: list[SoldComp],
    condition_tier: ConditionTier,
    category: Category = Category.GENERAL,
    active_bin_prices: list[float] | None = None,
    now: datetime | None = None,
    rules_config: RulesConfig | None = None,
) -> CompStats | None:
    """Compute cleaned, recency-weighted percentile stats for a single condition tier.

    When fewer than 5 sold comps are available, falls back to the active BIN floor
    (`p15` of live fixed-price listings) if available and flags low confidence.
    """
    cfg = rules_config or RulesConfig()
    reference_now = now or datetime.now(UTC)
    half_life = half_life_for_category(category, cfg)

    tier_comps = [c for c in comps if c.condition_tier == condition_tier]
    raw_n = len(tier_comps)

    prices = [c.landed_cost for c in tier_comps]
    kept_idx, removed_idx = remove_outliers_mad(prices, threshold=cfg.mad_z_threshold)

    kept_comps = [tier_comps[i] for i in kept_idx]
    kept_prices = [c.landed_cost for c in kept_comps]
    weights: list[float] = []
    for comp in kept_comps:
        sold_dt = comp.sold_date if comp.sold_date.tzinfo else comp.sold_date.replace(tzinfo=UTC)
        age_days = max(0.0, (reference_now - sold_dt).total_seconds() / 86400.0)
        weights.append(0.5 ** (age_days / half_life))

    n = len(kept_prices)
    if n >= 10:
        confidence = ConfidenceLevel.HIGH
    elif n >= 5:
        confidence = ConfidenceLevel.MEDIUM
    else:
        confidence = ConfidenceLevel.LOW

    if n >= 5:
        return CompStats(
            condition_tier=condition_tier,
            sample_size=n,
            raw_sample_size=raw_n,
            outliers_removed=len(removed_idx),
            p10=weighted_percentile(kept_prices, weights, 0.10),
            p15=weighted_percentile(kept_prices, weights, 0.15),
            p25=weighted_percentile(kept_prices, weights, 0.25),
            p50=weighted_percentile(kept_prices, weights, 0.50),
            p65=weighted_percentile(kept_prices, weights, 0.65),
            p75=weighted_percentile(kept_prices, weights, 0.75),
            confidence=confidence,
            half_life_days=half_life,
            used_active_bin_fallback=False,
        )

    valid_active = sorted(p for p in (active_bin_prices or []) if p > 0)
    if valid_active:
        active_p15 = round(_linear_percentile(valid_active, 0.15), 2)
        active_p25 = round(_linear_percentile(valid_active, 0.25), 2)
        active_p50 = round(_linear_percentile(valid_active, 0.50), 2)
        active_p65 = round(_linear_percentile(valid_active, 0.65), 2)
        active_p75 = round(_linear_percentile(valid_active, 0.75), 2)
        if kept_prices:
            sold_med = weighted_percentile(kept_prices, weights, 0.50)
            p50 = round(min(sold_med, active_p50), 2)
        else:
            p50 = active_p50
        p15 = round(min(active_p15, p50 * 0.85), 2)
        p25 = round(min(active_p25, p50 * 0.90), 2)
        return CompStats(
            condition_tier=condition_tier,
            sample_size=n,
            raw_sample_size=raw_n,
            outliers_removed=len(removed_idx),
            p10=round(p15 * 0.95, 2),
            p15=p15,
            p25=p25,
            p50=p50,
            p65=max(active_p65, p50),
            p75=max(active_p75, p50),
            confidence=ConfidenceLevel.LOW,
            half_life_days=half_life,
            used_active_bin_fallback=True,
            note="Limited sold history — benchmarked against active BIN floor (p15).",
        )

    if not kept_prices:
        return None

    return CompStats(
        condition_tier=condition_tier,
        sample_size=n,
        raw_sample_size=raw_n,
        outliers_removed=len(removed_idx),
        p10=weighted_percentile(kept_prices, weights, 0.10),
        p15=weighted_percentile(kept_prices, weights, 0.15),
        p25=weighted_percentile(kept_prices, weights, 0.25),
        p50=weighted_percentile(kept_prices, weights, 0.50),
        p65=weighted_percentile(kept_prices, weights, 0.65),
        p75=weighted_percentile(kept_prices, weights, 0.75),
        confidence=ConfidenceLevel.LOW,
        half_life_days=half_life,
        used_active_bin_fallback=False,
        note="Limited sold history (fewer than 5 sold comps).",
    )


def extract_deal_features(
    *,
    listing: Listing,
    spec: SearchSpec,
    stats: CompStats | None,
    target_price: float,
    median_price: float,
    discount_pct: float,
    similarity_score: float,
    radius_miles: int,
    manual_target_used: bool,
    minutes_remaining: float | None,
    damage_cue_count: int,
) -> DealFeatures:
    """Build a structured feature snapshot suitable for logging and future ML training."""
    return DealFeatures(
        category=spec.category.value,
        condition_tier=listing.condition_tier.value,
        landed_cost=listing.landed_cost,
        base_price=listing.effective_base_price,
        shipping_cost=0.0 if listing.local_pickup_only else listing.shipping_cost,
        median_price=median_price,
        target_price=target_price,
        p15_price=stats.p15 if stats else round(target_price * 0.9, 2),
        p25_price=stats.p25 if stats else target_price,
        p75_price=stats.p75 if stats else round(median_price * 1.15, 2),
        discount_pct=discount_pct,
        sample_size=stats.sample_size if stats else 0,
        confidence_level=stats.confidence.value if stats else ConfidenceLevel.MEDIUM.value,
        similarity_score=similarity_score,
        seller_feedback_pct=listing.seller.feedback_percentage,
        seller_feedback_score=listing.seller.feedback_score,
        returns_accepted=listing.returns_accepted,
        local_pickup_only=listing.local_pickup_only,
        distance_miles=listing.distance_miles,
        radius_miles=radius_miles,
        is_auction=listing.is_auction,
        has_buy_it_now=listing.has_buy_it_now,
        accepts_best_offer=listing.accepts_best_offer,
        bid_count=listing.bid_count,
        minutes_remaining=minutes_remaining,
        damage_cue_count=damage_cue_count,
        manual_target_used=manual_target_used,
    )


@dataclass
class ScoringContext:
    """Mutable state flowing sequentially through the ordered scoring rules."""

    listing: Listing
    spec: SearchSpec
    stats: CompStats | None
    config: RulesConfig
    landed_cost: float
    median_price: float
    target_price: float
    discount_pct: float
    confidence: ConfidenceLevel
    radius_miles: int
    score: float = 50.0
    risk_penalty: float = 0.0
    warnings: list[str] = field(default_factory=list)
    applied_rules: list[str] = field(default_factory=list)
    rule_breakdown: list[RuleContribution] = field(default_factory=list)
    is_local_pickup_within_radius: bool | None = None
    damage_cue_count: int = 0


class ScoringRule(Protocol):
    """Protocol for an ordered deterministic scoring rule."""

    name: str
    order: int
    enabled: bool

    def apply(self, ctx: ScoringContext) -> bool:
        """Adjust `ctx.score`, `ctx.risk_penalty`, or `ctx.warnings`; return True if applied."""
        ...


class BaseDiscountScoringRule:
    """Maps discount percentage vs comp median onto the 0-100 base score."""

    name = "base_discount_score"
    order = 10

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: ScoringContext) -> bool:
        delta = round(ctx.discount_pct * 1.6, 1)
        ctx.score = 50.0 + (ctx.discount_pct * 1.6)
        ctx.rule_breakdown.append(
            RuleContribution(
                rule=self.name,
                delta=delta,
                detail=f"Base 50.0 + ({ctx.discount_pct:+.1f}% vs ${ctx.median_price:.2f} median x 1.6)",
                kind="score",
            )
        )
        return True


class ConfidenceAdjustmentRule:
    """Rewards high-confidence comp cohorts and down-weights sparse histories."""

    name = "confidence_adjustment"
    order = 20

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: ScoringContext) -> bool:
        if ctx.confidence == ConfidenceLevel.HIGH:
            ctx.score += 5.0
            ctx.rule_breakdown.append(
                RuleContribution(
                    rule=self.name,
                    delta=5.0,
                    detail="High comp confidence (n >= 10)",
                    kind="score",
                )
            )
            return True
        if ctx.confidence == ConfidenceLevel.LOW:
            ctx.score -= 8.0
            ctx.rule_breakdown.append(
                RuleContribution(
                    rule=self.name,
                    delta=-8.0,
                    detail="Low comp confidence (fewer than 5 sold comps)",
                    kind="penalty",
                )
            )
            return True
        return False


class LocalPickupRadiusRule:
    """Checks distance against configured drive radius for local-pickup-only listings."""

    name = "local_pickup_radius_check"
    order = 30

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: ScoringContext) -> bool:
        if not ctx.listing.local_pickup_only:
            return False
        if ctx.listing.distance_miles is not None:
            within = ctx.listing.distance_miles <= ctx.radius_miles
            ctx.is_local_pickup_within_radius = within
            if not within:
                msg = f"Local pickup only ({ctx.listing.distance_miles:.0f} mi away > {ctx.radius_miles} mi radius)"
                ctx.warnings.append(msg)
                ctx.risk_penalty += ctx.config.penalty_out_of_radius
                ctx.rule_breakdown.append(
                    RuleContribution(
                        rule=self.name,
                        delta=-ctx.config.penalty_out_of_radius,
                        detail=msg,
                        kind="penalty",
                    )
                )
                return True
            ctx.rule_breakdown.append(
                RuleContribution(
                    rule=self.name,
                    delta=0.0,
                    detail=f"Local pickup within radius ({ctx.listing.distance_miles:.1f} mi <= {ctx.radius_miles} mi)",
                    kind="info",
                )
            )
            return False
        msg = "Local pickup only — verify seller distance"
        ctx.warnings.append(msg)
        ctx.risk_penalty += 5.0
        ctx.rule_breakdown.append(
            RuleContribution(
                rule=self.name,
                delta=-5.0,
                detail=msg,
                kind="penalty",
            )
        )
        return True


class SellerReputationRule:
    """Applies risk penalties for low seller feedback percentage or low volume."""

    name = "seller_reputation_check"
    order = 40

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: ScoringContext) -> bool:
        fired = False
        if ctx.listing.seller.feedback_percentage < ctx.config.min_seller_feedback_pct:
            msg = f"Low seller feedback ({ctx.listing.seller.feedback_percentage:.1f}%)"
            ctx.warnings.append(msg)
            ctx.risk_penalty += ctx.config.penalty_low_feedback_pct
            ctx.rule_breakdown.append(
                RuleContribution(
                    rule=self.name,
                    delta=-ctx.config.penalty_low_feedback_pct,
                    detail=msg,
                    kind="penalty",
                )
            )
            fired = True
        if ctx.listing.seller.feedback_score < ctx.config.min_seller_feedback_score:
            msg = f"New/low-volume seller ({ctx.listing.seller.feedback_score} feedback)"
            ctx.warnings.append(msg)
            ctx.risk_penalty += ctx.config.penalty_low_feedback_score
            ctx.rule_breakdown.append(
                RuleContribution(
                    rule=self.name,
                    delta=-ctx.config.penalty_low_feedback_score,
                    detail=msg,
                    kind="penalty",
                )
            )
            fired = True
        return fired


class ReturnsPolicyRule:
    """Flags no-returns listings on higher-risk categories (electronics and apparel)."""

    name = "returns_policy_check"
    order = 50

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: ScoringContext) -> bool:
        if not ctx.listing.returns_accepted and ctx.spec.category in {
            Category.PC_HARDWARE,
            Category.APPAREL,
        }:
            msg = "Returns not accepted"
            ctx.warnings.append(msg)
            ctx.risk_penalty += ctx.config.penalty_no_returns
            ctx.rule_breakdown.append(
                RuleContribution(
                    rule=self.name,
                    delta=-ctx.config.penalty_no_returns,
                    detail=msg,
                    kind="penalty",
                )
            )
            return True
        return False


class TitleDamageCueRule:
    """Detects condition-risk terms in listing titles (`cracked`, `untested`, `as-is`, etc.)."""

    name = "title_damage_cues"
    order = 60

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: ScoringContext) -> bool:
        title_lower = ctx.listing.title.lower()
        found = [cue for cue in _DAMAGE_CUES if cue in title_lower]
        ctx.damage_cue_count = len(found)
        if not found:
            return False
        msg = f"Condition cue in title: {', '.join(found[:2])}"
        ctx.warnings.append(msg)
        ctx.risk_penalty += ctx.config.penalty_damage_cue
        ctx.rule_breakdown.append(
            RuleContribution(
                rule=self.name,
                delta=-ctx.config.penalty_damage_cue,
                detail=msg,
                kind="penalty",
            )
        )
        return True


class DealRanker(Protocol):
    """Swappable scorer/ranker interface designed so a local ML model can replace rules later.

    Any custom implementation (e.g. a locally trained LightGBM or scikit-learn ranker
    trained on exported `alert_feedback_log` rows) only needs to satisfy this protocol.
    """

    @property
    def name(self) -> str: ...

    def score_listing(
        self,
        listing: Listing,
        spec: SearchSpec,
        stats_by_condition: dict[ConditionTier, CompStats],
        similarity_score: float = 1.0,
        radius_miles: int = 20,
        manual_max_landed: float | None = None,
        now: datetime | None = None,
    ) -> ScoredDeal | None: ...

    def rank_deals(self, deals: list[ScoredDeal]) -> list[ScoredDeal]: ...


class RuleBasedDealScorer:
    """Default pure-rules `DealRanker` using an ordered, configurable scoring pipeline."""

    def __init__(
        self,
        rules_config: RulesConfig | None = None,
        scoring_rules: list[ScoringRule] | None = None,
    ) -> None:
        self._config = rules_config or RulesConfig()
        default_rules: list[ScoringRule] = [
            BaseDiscountScoringRule(),
            ConfidenceAdjustmentRule(),
            LocalPickupRadiusRule(),
            SellerReputationRule(),
            ReturnsPolicyRule(),
            TitleDamageCueRule(),
        ]
        self._rules = sorted(
            scoring_rules if scoring_rules is not None else default_rules,
            key=lambda r: r.order,
        )

    @property
    def name(self) -> str:
        return "rule_based_v1"

    @property
    def rules(self) -> list[ScoringRule]:
        return list(self._rules)

    def select_benchmark_stats(
        self,
        listing: Listing,
        stats_by_condition: dict[ConditionTier, CompStats],
    ) -> CompStats | None:
        """Select same-condition stats, or cross-condition fallback when New <= Used comps."""
        same = stats_by_condition.get(listing.condition_tier)
        if listing.condition_tier == ConditionTier.FOR_PARTS:
            return same

        used_stats = stats_by_condition.get(ConditionTier.USED)
        if same is None:
            if _CONDITION_RANK[listing.condition_tier] > _CONDITION_RANK[ConditionTier.USED]:
                return used_stats
            return None

        if (
            used_stats is not None
            and _CONDITION_RANK[listing.condition_tier] > _CONDITION_RANK[ConditionTier.USED]
            and same.confidence == ConfidenceLevel.LOW
            and used_stats.confidence != ConfidenceLevel.LOW
        ):
            return used_stats

        return same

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
        stats = self.select_benchmark_stats(listing, stats_by_condition)
        if stats is None and manual_max_landed is None:
            return None

        landed = listing.landed_cost
        cfg = self._config

        if manual_max_landed is not None:
            target_price = round(manual_max_landed, 2)
            median_price = stats.p50 if stats is not None else round(manual_max_landed / 0.85, 2)
            confidence = stats.confidence if stats is not None else ConfidenceLevel.MEDIUM
            p15 = stats.p15 if stats is not None else round(manual_max_landed * 0.9, 2)
            p65 = stats.p65 if stats is not None else round(median_price * 1.1, 2)
            initial_warnings: list[str] = []
        else:
            assert stats is not None
            median_price = stats.p50
            confidence = stats.confidence
            p15 = stats.p15
            p65 = stats.p65
            extra_ratio = cfg.medium_confidence_extra_discount_pct / 100.0
            target_price = (
                round(
                    min(
                        stats.p25,
                        median_price * (1.0 - (cfg.good_deal_discount_pct / 100.0) - extra_ratio),
                    ),
                    2,
                )
                if confidence == ConfidenceLevel.MEDIUM
                else stats.p25
            )
            initial_warnings = [stats.note] if stats.note else []

        discount_ratio = (median_price - landed) / median_price if median_price > 0 else 0.0
        discount_pct = round(discount_ratio * 100.0, 1)

        extra_pct = (
            cfg.medium_confidence_extra_discount_pct
            if confidence == ConfidenceLevel.MEDIUM
            else 0.0
        )
        steal_discount = (cfg.steal_discount_pct + extra_pct) / 100.0
        good_discount = (cfg.good_deal_discount_pct + extra_pct) / 100.0

        if manual_max_landed is not None:
            if landed <= manual_max_landed * 0.88:
                verdict = DealVerdict.STEAL
            elif landed <= manual_max_landed:
                verdict = DealVerdict.GOOD_DEAL
            elif landed <= max(p65, manual_max_landed * 1.15):
                verdict = DealVerdict.FAIR
            else:
                verdict = DealVerdict.HIGH
        else:
            if landed <= p15 or discount_ratio >= steal_discount:
                verdict = DealVerdict.STEAL
            elif landed <= target_price or discount_ratio >= good_discount:
                verdict = DealVerdict.GOOD_DEAL
            elif landed <= p65:
                verdict = DealVerdict.FAIR
            else:
                verdict = DealVerdict.HIGH

        ctx = ScoringContext(
            listing=listing,
            spec=spec,
            stats=stats,
            config=cfg,
            landed_cost=landed,
            median_price=median_price,
            target_price=target_price,
            discount_pct=discount_pct,
            confidence=confidence,
            radius_miles=radius_miles,
            warnings=initial_warnings,
        )

        for rule in self._rules:
            if not rule.enabled:
                continue
            if rule.apply(ctx):
                ctx.applied_rules.append(rule.name)

        final_score = max(0.0, min(100.0, round(ctx.score - ctx.risk_penalty, 1)))

        auction_eval = None
        if listing.is_auction and listing.item_end_date is not None:
            auction_eval = evaluate_auction(
                listing=listing,
                comp_median=median_price,
                target_deal_price=target_price,
                now=now,
            )

        features = extract_deal_features(
            listing=listing,
            spec=spec,
            stats=stats,
            target_price=target_price,
            median_price=median_price,
            discount_pct=discount_pct,
            similarity_score=similarity_score,
            radius_miles=radius_miles,
            manual_target_used=manual_max_landed is not None,
            minutes_remaining=auction_eval.minutes_remaining if auction_eval else None,
            damage_cue_count=ctx.damage_cue_count,
        )

        return ScoredDeal(
            listing=listing,
            landed_cost=landed,
            discount_pct=discount_pct,
            score=final_score,
            verdict=verdict,
            target_price=target_price,
            median_price=median_price,
            confidence=confidence,
            similarity_score=similarity_score,
            warnings=ctx.warnings,
            risk_penalty=ctx.risk_penalty,
            auction_eval=auction_eval,
            is_local_pickup_within_radius=ctx.is_local_pickup_within_radius,
            features=features,
            applied_rules=ctx.applied_rules,
            rule_breakdown=ctx.rule_breakdown,
            scorer_name=self.name,
        )

    def rank_deals(self, deals: list[ScoredDeal]) -> list[ScoredDeal]:
        """Rank scored deals descending by score, breaking ties by lowest landed cost."""
        return sorted(deals, key=lambda d: (-d.score, d.landed_cost))


DealScorer = RuleBasedDealScorer
