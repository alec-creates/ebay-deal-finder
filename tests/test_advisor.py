"""Tests for price-high tips, Best Offer suggestions, alternatives, and external links."""

from __future__ import annotations

from ebay_deal_finder.engine.advisor import MarketAdvisor
from ebay_deal_finder.engine.normalizer import QueryNormalizer
from ebay_deal_finder.models import (
    BuyingOption,
    CompStats,
    ConditionTier,
    ConfidenceLevel,
    DealVerdict,
    Listing,
    ScoredDeal,
)


def test_price_high_tip_with_best_offer_recommendations() -> None:
    advisor = MarketAdvisor()
    stats = {
        ConditionTier.USED: CompStats(
            condition_tier=ConditionTier.USED,
            sample_size=14,
            raw_sample_size=14,
            outliers_removed=0,
            p10=210.0,
            p15=220.0,
            p25=230.0,
            p50=245.0,
            p65=260.0,
            p75=270.0,
            confidence=ConfidenceLevel.HIGH,
            half_life_days=60.0,
        )
    }
    overpriced_listing = Listing(
        item_id="1",
        title="Arc'teryx Atom LT Jacket M",
        price=300.0,
        shipping_cost=10.0,
        buying_options=[BuyingOption.FIXED_PRICE, BuyingOption.BEST_OFFER],
        item_web_url="https://www.ebay.com/itm/1",
    )
    deal = ScoredDeal(
        listing=overpriced_listing,
        landed_cost=310.0,
        discount_pct=-26.5,
        score=10.0,
        verdict=DealVerdict.HIGH,
        target_price=230.0,
        median_price=245.0,
        confidence=ConfidenceLevel.HIGH,
        similarity_score=0.95,
    )

    tip = advisor.build_price_high_tip([deal], stats)
    assert tip is not None
    assert tip.active_floor == 310.0
    assert tip.comp_median == 245.0
    assert len(tip.best_offer_candidates) == 1
    assert tip.best_offer_candidates[0]["suggested_offer"] <= 245.0
    assert any("Best Offer" in r for r in tip.recommendations)


def test_category_routed_external_links_and_alternatives() -> None:
    normalizer = QueryNormalizer()
    advisor = MarketAdvisor()

    auto_spec = normalizer.normalize("NA Miata hardtops")
    auto_links = advisor.build_external_links(auto_spec, zip_code="42001", radius_miles=20)
    names = {link.marketplace for link in auto_links}
    assert {"RockAuto", "FCP Euro", "Craigslist", "Miata.net Classifieds"} <= names
    cl_link = next(link for link in auto_links if link.marketplace == "Craigslist")
    assert "postal=42001" in cl_link.url
    assert "search_distance=20" in cl_link.url
    assert len(advisor.suggest_alternatives(auto_spec)) == 3

    ram_spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")
    ram_links = {link.marketplace for link in advisor.build_external_links(ram_spec)}
    assert {
        "PCPartPicker",
        "Keepa (Amazon Price History)",
        "Newegg",
        "Reddit r/hardwareswap",
    } <= ram_links
    assert len(advisor.suggest_alternatives(ram_spec)) == 3

    apparel_spec = normalizer.normalize("Arc'teryx Atom LT jacket M")
    apparel_links = {link.marketplace for link in advisor.build_external_links(apparel_spec)}
    assert {"Grailed", "Poshmark", "Depop", "Mercari", "Geartrade"} <= apparel_links
    assert len(advisor.suggest_alternatives(apparel_spec)) == 3
