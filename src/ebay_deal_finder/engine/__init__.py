"""Core pure-rules intelligence engine and swappable ML-ready DealRanker interface."""

from ebay_deal_finder.engine.advisor import MarketAdvisor
from ebay_deal_finder.engine.auction import evaluate_auction
from ebay_deal_finder.engine.filtering import (
    BundleLotRule,
    CompFilter,
    CompFilterRule,
    HardExcludePhraseRule,
    NegativeKeywordRule,
    SpecMismatchRule,
    normalize_condition_tier,
)
from ebay_deal_finder.engine.normalizer import (
    ApparelSpecRule,
    AutoPartsRule,
    FallbackKeywordsRule,
    NormalizationRule,
    PartNumberRule,
    PcHardwareSpecRule,
    QueryNormalizer,
)
from ebay_deal_finder.engine.rules import (
    AlertTriggerContext,
    AlertTriggerDecision,
    AlertTriggerPipeline,
    AlertTriggerRule,
    AuctionStageTriggerRule,
    BinVerdictTriggerRule,
    LocalPickupTriggerRule,
    QuietHoursTriggerRule,
)
from ebay_deal_finder.engine.scoring import (
    DealRanker,
    DealScorer,
    RuleBasedDealScorer,
    ScoringRule,
    compute_comp_stats,
    extract_deal_features,
    remove_outliers_mad,
)

__all__ = [
    "AlertTriggerContext",
    "AlertTriggerDecision",
    "AlertTriggerPipeline",
    "AlertTriggerRule",
    "ApparelSpecRule",
    "AuctionStageTriggerRule",
    "AutoPartsRule",
    "BinVerdictTriggerRule",
    "BundleLotRule",
    "CompFilter",
    "CompFilterRule",
    "DealRanker",
    "DealScorer",
    "FallbackKeywordsRule",
    "HardExcludePhraseRule",
    "LocalPickupTriggerRule",
    "MarketAdvisor",
    "NegativeKeywordRule",
    "NormalizationRule",
    "PartNumberRule",
    "PcHardwareSpecRule",
    "QueryNormalizer",
    "QuietHoursTriggerRule",
    "RuleBasedDealScorer",
    "ScoringRule",
    "SpecMismatchRule",
    "compute_comp_stats",
    "evaluate_auction",
    "extract_deal_features",
    "normalize_condition_tier",
    "remove_outliers_mad",
]
