"""Tests for comparable matching, condition bucketing, and noise filtering rules."""

from __future__ import annotations

from ebay_deal_finder.config import RulesConfig
from ebay_deal_finder.engine.filtering import CompFilter, normalize_condition_tier
from ebay_deal_finder.engine.normalizer import QueryNormalizer
from ebay_deal_finder.models import ConditionTier, Listing, SoldComp


def test_condition_bucketing_isolates_for_parts_from_used() -> None:
    assert normalize_condition_tier("Used", None, "G.SKILL DDR5 32GB UNTESTED FOR PARTS") == (
        ConditionTier.FOR_PARTS
    )
    assert normalize_condition_tier("Used", "7000", "Clean item") == ConditionTier.FOR_PARTS
    assert normalize_condition_tier("New", "1000", "Sealed kit") == ConditionTier.NEW
    assert normalize_condition_tier("Open box", "1500", "Like new") == (
        ConditionTier.OPEN_BOX_REFURB
    )
    assert normalize_condition_tier("Pre-owned", "3000", "Arc'teryx jacket") == ConditionTier.USED


def test_hard_excludes_and_flare_x5_not_mistaken_for_bundle() -> None:
    normalizer = QueryNormalizer()
    comp_filter = CompFilter()
    spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")

    assert comp_filter.is_hard_excluded("G.SKILL 32GB DDR5 6000 CL30 BOX ONLY", spec)[0] is True
    assert comp_filter.is_hard_excluded("Lot of 4 32GB DDR5 6000 CL30 RAM", spec)[0] is True
    assert comp_filter.is_hard_excluded("32GB DDR5 6000 CL30 (x2) bundle", spec)[0] is True
    # Model name "Flare X5" must NOT be flagged as a bundle multiplier
    assert (
        comp_filter.is_hard_excluded(
            "G.SKILL Flare X5 32GB (2x16GB) DDR5 6000 CL30 Desktop RAM", spec
        )[0]
        is False
    )


def test_spec_mismatch_filtering_ram_and_apparel() -> None:
    normalizer = QueryNormalizer()
    comp_filter = CompFilter()

    ram_spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")
    assert comp_filter.is_hard_excluded("Crucial 16GB DDR5 6000 CL30 RAM", ram_spec)[0] is True
    assert comp_filter.is_hard_excluded("Corsair 32GB DDR5 6000 CL36 RAM", ram_spec)[0] is True
    assert comp_filter.is_hard_excluded("Corsair 32GB DDR5 6000 CL30 SODIMM", ram_spec)[0] is True

    jacket_spec = normalizer.normalize("Arc'teryx Atom LT jacket M")
    assert comp_filter.is_hard_excluded("Arc'teryx Atom LT Jacket Men's XL", jacket_spec)[0] is True
    assert (
        comp_filter.is_hard_excluded("Arcteryx Atom LT Jacket Men's Medium Black", jacket_spec)[0]
        is False
    )


def test_filter_comps_and_listings_with_extra_excludes_and_configurable_rules() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("NA Miata hardtops")
    comp_filter = CompFilter()

    comps = [
        SoldComp(title="1994 NA Mazda Miata OEM Hardtop Red", price=1750.0),
        SoldComp(title="NA Miata Hardtop Side Latch Bracket Kit", price=110.0),
        SoldComp(title="NA Miata Hardtop Red Cracked Shell FOR PARTS", price=450.0),
    ]
    kept = comp_filter.filter_comps(comps, spec)
    assert len(kept) == 2
    tiers = {c.condition_tier for c in kept}
    assert ConditionTier.USED in tiers
    assert ConditionTier.FOR_PARTS in tiers

    listings = [
        Listing(item_id="1", title="1993 NA Mazda Miata OEM Hardtop Red", price=1350.0),
        Listing(item_id="2", title="1993 NA Mazda Miata OEM Hardtop Primer", price=1400.0),
    ]
    filtered = comp_filter.filter_listings(listings, spec, extra_excludes=["primer"])
    assert [item.item_id for item, _ in filtered] == ["1"]

    # Disabling spec mismatch filter allows 16GB through if configured
    relaxed_filter = CompFilter(rules_config=RulesConfig(enable_spec_mismatch_filter=False))
    ram_spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")
    assert relaxed_filter.is_hard_excluded("Crucial 16GB DDR5 6000 CL30 RAM", ram_spec)[0] is False
