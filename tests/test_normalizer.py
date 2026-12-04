"""Tests for the ordered, configurable query normalization rule pipeline."""

from __future__ import annotations

from ebay_deal_finder.config import RulesConfig
from ebay_deal_finder.engine.normalizer import NormalizationContext, QueryNormalizer
from ebay_deal_finder.models import Category


def test_normalize_part_number_extracts_variants_and_auto_category() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("NA01-R1-810")

    assert spec.category == Category.AUTO_PARTS
    assert "NA01-R1-810" in spec.part_numbers
    assert "NA01R1810" in spec.part_numbers
    assert spec.specs["mpn"] == "NA01-R1-810"
    assert "Mazda" in spec.synonyms
    assert "part_number_extractor" in spec.matched_rules


def test_normalize_pc_hardware_ram_specs_and_excludes() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")

    assert spec.category == Category.PC_HARDWARE
    assert spec.specs["capacity"] == "32GB"
    assert spec.specs["generation"] == "DDR5"
    assert spec.specs["speed"] == "6000"
    assert spec.specs["latency"] == "CL30"
    assert spec.specs["form_factor"] == "UDIMM"
    assert spec.specs["ecc"] == "Non-ECC"
    assert "sodimm" in spec.exclude_keywords
    assert "ddr4" in spec.exclude_keywords
    assert spec.ebay_aspect_filters["Total Capacity"] == ["32GB"]
    assert "pc_hardware_spec_parser" in spec.matched_rules


def test_normalize_ram_kit_and_sodimm() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("2x16GB DDR5 5600 SODIMM laptop RAM")

    assert spec.category == Category.PC_HARDWARE
    assert spec.specs["capacity"] == "32GB"
    assert spec.specs["kit"] == "2x16GB"
    assert spec.specs["form_factor"] == "SODIMM"
    assert "udimm" in spec.exclude_keywords


def test_normalize_apparel_brand_size_and_aspects() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("Arc'teryx Atom LT jacket M")

    assert spec.category == Category.APPAREL
    assert spec.specs["brand"] == "Arc'teryx"
    assert spec.specs["size"] == "M"
    assert spec.specs["size_long"] == "Medium"
    assert spec.ebay_aspect_filters["Size"] == ["M", "Medium"]
    assert spec.ebay_aspect_filters["Brand"] == ["Arc'teryx"]
    assert "apparel_spec_parser" in spec.matched_rules


def test_normalize_followed_idea_miata_hardtops() -> None:
    normalizer = QueryNormalizer()
    spec = normalizer.normalize("NA Miata hardtops")

    assert spec.category == Category.AUTO_PARTS
    assert spec.local_pickup_preferred is True
    assert "1990-1997" in spec.synonyms
    assert "MX-5" in spec.synonyms
    for accessory in ("latch", "bracket", "seal", "cover", "stand", "defrost", "hardware"):
        assert accessory in spec.exclude_keywords
    assert "auto_parts_idea_expander" in spec.matched_rules


def test_normalization_rule_pipeline_respects_config_toggles_and_custom_order() -> None:
    cfg = RulesConfig(enable_pc_hardware_rule=False)
    normalizer = QueryNormalizer(rules_config=cfg)
    spec = normalizer.normalize("32GB DDR5 6000 CL30 RAM")

    assert spec.category == Category.GENERAL
    assert "pc_hardware_spec_parser" not in spec.matched_rules
    assert "fallback_keywords" in spec.matched_rules

    class CustomBrandRule:
        name = "custom_brand_rule"
        order = 5
        enabled = True

        def apply(self, ctx: NormalizationContext) -> bool:
            if "thinkpad" in ctx.lower:
                ctx.exclude_keywords.append("charger")
                return True
            return False

    custom_normalizer = QueryNormalizer(rules=[CustomBrandRule()])
    custom_spec = custom_normalizer.normalize("Lenovo ThinkPad T14")
    assert "charger" in custom_spec.exclude_keywords
    assert custom_spec.matched_rules == ["custom_brand_rule"]
