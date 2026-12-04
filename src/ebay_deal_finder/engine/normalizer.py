"""Ordered, configurable rules-based query normalization pipeline (no LLM required)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

from ebay_deal_finder.config import RulesConfig
from ebay_deal_finder.models import Category, SearchSpec

_PART_NUMBER_RE = re.compile(
    r"\b(?=[A-Z0-9-]{6,20}\b)(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*\d)[A-Z0-9]+(?:-[A-Z0-9]+)+\b",
    re.IGNORECASE,
)
_COMPACT_MPN_RE = re.compile(
    r"\b(?=[A-Z0-9]{8,16}\b)(?=[A-Z0-9]*[A-Z]{2})(?=[A-Z0-9]*\d{3})[A-Z0-9]+\b",
    re.IGNORECASE,
)

_RAM_CAPACITY_RE = re.compile(r"\b(\d{1,3})\s*gb\b", re.IGNORECASE)
_RAM_KIT_RE = re.compile(r"\b(\d)\s*x\s*(\d{1,2})\s*gb\b", re.IGNORECASE)
_DDR_GEN_RE = re.compile(r"\b(ddr[345])\b", re.IGNORECASE)
_RAM_SPEED_RE = re.compile(
    r"\b(2400|2666|3000|3200|3600|4800|5200|5600|6000|6400|6800|7200)\s*(?:mhz|mt/?s)?\b",
    re.IGNORECASE,
)
_CL_TIMING_RE = re.compile(r"\b(cl\d{2})\b", re.IGNORECASE)

_APPAREL_BRANDS = {
    "arc'teryx": "Arc'teryx",
    "arcteryx": "Arc'teryx",
    "patagonia": "Patagonia",
    "north face": "The North Face",
    "carhartt": "Carhartt",
    "nike": "Nike",
    "adidas": "Adidas",
    "levis": "Levi's",
    "levi's": "Levi's",
    "filson": "Filson",
    "pendleton": "Pendleton",
    "barbour": "Barbour",
    "salomon": "Salomon",
}
_APPAREL_TERMS = {
    "jacket",
    "hoody",
    "hoodie",
    "coat",
    "parka",
    "fleece",
    "vest",
    "shirt",
    "pants",
    "jeans",
    "boots",
    "shoes",
    "sneakers",
    "pullover",
    "sweater",
    "shell",
}
_SIZE_MAP: dict[str, tuple[str, str]] = {
    "xs": ("XS", "Extra Small"),
    "xsmall": ("XS", "Extra Small"),
    "s": ("S", "Small"),
    "sm": ("S", "Small"),
    "small": ("S", "Small"),
    "m": ("M", "Medium"),
    "med": ("M", "Medium"),
    "medium": ("M", "Medium"),
    "l": ("L", "Large"),
    "lg": ("L", "Large"),
    "large": ("L", "Large"),
    "xl": ("XL", "Extra Large"),
    "xlarge": ("XL", "Extra Large"),
    "xxl": ("XXL", "2XL"),
    "2xl": ("XXL", "2XL"),
}

_PC_HARDWARE_TERMS = {
    "ram",
    "memory",
    "ddr5",
    "ddr4",
    "ddr3",
    "udimm",
    "sodimm",
    "gpu",
    "rtx",
    "radeon",
    "rx",
    "cpu",
    "ryzen",
    "intel",
    "nvme",
    "ssd",
    "motherboard",
    "psu",
    "dimm",
}

_AUTO_TERMS = {
    "miata",
    "mx-5",
    "mx5",
    "hardtop",
    "hardtops",
    "oem",
    "bumper",
    "fender",
    "coilover",
    "coilovers",
    "exhaust",
    "headlight",
    "taillight",
    "caliper",
    "alternator",
    "radiator",
    "differential",
    "torsen",
    "transmission",
    "mazda",
    "honda",
    "toyota",
    "subaru",
    "bmw",
    "porsche",
    "ford",
    "chevy",
    "latch",
}

_HARDTOP_EXCLUDES = [
    "latch",
    "bracket",
    "seal",
    "cover",
    "stand",
    "defrost",
    "hardware",
    "bolt",
    "striker",
    "cart",
    "hoist",
    "cable",
    "pigtail",
    "weatherstrip",
]


@dataclass
class NormalizationContext:
    """Mutable state passed sequentially through each ordered `NormalizationRule`."""

    raw_query: str
    cleaned_query: str
    lower: str
    tokens: list[str]
    token_set: set[str]
    category: Category = Category.GENERAL
    part_numbers: list[str] = field(default_factory=list)
    specs: dict[str, str] = field(default_factory=dict)
    include_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    synonyms: list[str] = field(default_factory=list)
    aspect_filters: dict[str, list[str]] = field(default_factory=dict)
    category_ids: list[str] = field(default_factory=list)
    local_pickup_preferred: bool = False
    matched_rules: list[str] = field(default_factory=list)


class NormalizationRule(Protocol):
    """Protocol for an ordered deterministic query-normalization rule."""

    name: str
    order: int
    enabled: bool

    def apply(self, ctx: NormalizationContext) -> bool:
        """Mutate `ctx` if rule applies; return True when the rule fired."""
        ...


class PartNumberRule:
    """Extracts OEM part numbers / MPNs and generates hyphen-stripped variants."""

    name = "part_number_extractor"
    order = 10

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: NormalizationContext) -> bool:
        found: list[str] = []
        for match in _PART_NUMBER_RE.findall(ctx.cleaned_query):
            upper = match.upper()
            if re.fullmatch(r"DDR[345]-\d{4}", upper) or upper in {"MX-5", "X-5"}:
                continue
            compact = upper.replace("-", "")
            found.append(upper)
            if compact != upper:
                found.append(compact)

        if not found:
            for match in _COMPACT_MPN_RE.findall(ctx.cleaned_query):
                upper = match.upper()
                if not re.fullmatch(r"\d+GB", upper):
                    found.append(upper)

        if not found:
            return False

        ctx.part_numbers = list(dict.fromkeys(found))
        primary_pn = ctx.part_numbers[0]
        ctx.specs["mpn"] = primary_pn
        for variant in ctx.part_numbers:
            ctx.include_keywords.append(variant.lower())
        if primary_pn.upper().startswith("NA01"):
            ctx.synonyms.extend(["Mazda", "Miata", "MX-5", "1990-1997"])
            ctx.specs["vehicle"] = "1990-1997 Mazda Miata NA"
        if ctx.category == Category.GENERAL:
            ctx.category = Category.AUTO_PARTS
            ctx.category_ids.append("6000")
        return True


class PcHardwareSpecRule:
    """Parses RAM/PC hardware capacity, DDR generation, speed, CL timing, and form factor."""

    name = "pc_hardware_spec_parser"
    order = 20

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: NormalizationContext) -> bool:
        if not (ctx.token_set & _PC_HARDWARE_TERMS or _DDR_GEN_RE.search(ctx.lower)):
            return False

        ctx.category = Category.PC_HARDWARE
        ctx.category_ids = ["170083"]

        if kit_match := _RAM_KIT_RE.search(ctx.lower):
            sticks, per_stick = int(kit_match.group(1)), int(kit_match.group(2))
            ctx.specs["capacity"] = f"{sticks * per_stick}GB"
            ctx.specs["kit"] = f"{sticks}x{per_stick}GB"
        elif cap_match := _RAM_CAPACITY_RE.search(ctx.lower):
            ctx.specs["capacity"] = f"{cap_match.group(1)}GB"

        if "capacity" in ctx.specs:
            ctx.include_keywords.append(ctx.specs["capacity"].lower())
            ctx.aspect_filters["Total Capacity"] = [ctx.specs["capacity"]]

        if ddr_match := _DDR_GEN_RE.search(ctx.lower):
            gen = ddr_match.group(1).upper()
            ctx.specs["generation"] = gen
            ctx.include_keywords.append(gen.lower())
            ctx.aspect_filters["Type"] = [gen]
            for other in ("ddr3", "ddr4", "ddr5"):
                if other != gen.lower():
                    ctx.exclude_keywords.append(other)

        if speed_match := _RAM_SPEED_RE.search(ctx.lower):
            speed = speed_match.group(1)
            ctx.specs["speed"] = speed
            ctx.include_keywords.append(speed)

        if cl_match := _CL_TIMING_RE.search(ctx.lower):
            cl = cl_match.group(1).upper()
            ctx.specs["latency"] = cl
            ctx.include_keywords.append(cl.lower())

        if "sodimm" in ctx.lower or "so-dimm" in ctx.lower or "laptop" in ctx.lower:
            ctx.specs["form_factor"] = "SODIMM"
            ctx.include_keywords.append("sodimm")
            ctx.exclude_keywords.append("udimm")
        elif "ram" in ctx.lower or "memory" in ctx.lower or "generation" in ctx.specs:
            ctx.specs["form_factor"] = "UDIMM"
            ctx.exclude_keywords.extend(["sodimm", "so-dimm", "laptop"])

        if "ecc" in ctx.lower and "non-ecc" not in ctx.lower:
            ctx.specs["ecc"] = "ECC"
            ctx.include_keywords.append("ecc")
        elif "generation" in ctx.specs:
            ctx.specs["ecc"] = "Non-ECC"
            ctx.exclude_keywords.extend(["rdimm", "lrdimm", "server"])

        return True


class ApparelSpecRule:
    """Extracts apparel brand, gender department, normalized size, and aspect filters."""

    name = "apparel_spec_parser"
    order = 30

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: NormalizationContext) -> bool:
        if ctx.category == Category.PC_HARDWARE:
            return False
        if not (ctx.token_set & _APPAREL_TERMS or any(b in ctx.lower for b in _APPAREL_BRANDS)):
            return False

        ctx.category = Category.APPAREL
        ctx.category_ids = ["11450"]

        for key, canonical in _APPAREL_BRANDS.items():
            if key in ctx.lower:
                ctx.specs["brand"] = canonical
                ctx.include_keywords.append(key.replace("'", ""))
                ctx.aspect_filters["Brand"] = [canonical]
                break

        if any(g in ctx.tokens for g in ("mens", "men's", "men", "male")):
            ctx.specs["department"] = "Men"
            ctx.aspect_filters["Department"] = ["Men"]
            ctx.exclude_keywords.extend(["women", "womens", "women's", "youth", "kids"])
        elif any(g in ctx.tokens for g in ("womens", "women's", "women", "female")):
            ctx.specs["department"] = "Women"
            ctx.aspect_filters["Department"] = ["Women"]
            ctx.exclude_keywords.extend(["men", "mens", "men's", "youth", "kids"])

        for idx, tok in enumerate(ctx.tokens):
            clean_tok = tok.strip("'\"")
            if clean_tok in _SIZE_MAP:
                is_single_letter = len(clean_tok) == 1
                preceded_by_size = idx > 0 and ctx.tokens[idx - 1] == "size"
                is_last_two = idx >= len(ctx.tokens) - 2
                if not is_single_letter or preceded_by_size or is_last_two:
                    short_sz, long_sz = _SIZE_MAP[clean_tok]
                    ctx.specs["size"] = short_sz
                    ctx.specs["size_long"] = long_sz
                    ctx.aspect_filters["Size"] = [short_sz, long_sz]
                    break

        for tok in ctx.tokens:
            if tok not in _SIZE_MAP and tok not in {"size", "mens", "men's", "womens", "women's"}:
                ctx.include_keywords.append(tok.replace("'", ""))

        return True


class AutoPartsRule:
    """Expands automotive chassis synonyms, negative accessory keywords, and pickup flags."""

    name = "auto_parts_idea_expander"
    order = 40

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: NormalizationContext) -> bool:
        if ctx.category in {Category.PC_HARDWARE, Category.APPAREL}:
            return False
        if not (ctx.token_set & _AUTO_TERMS):
            return False

        ctx.category = Category.AUTO_PARTS
        if "6000" not in ctx.category_ids:
            ctx.category_ids.append("6000")

        if "miata" in ctx.lower or "mx-5" in ctx.lower or "mx5" in ctx.lower:
            ctx.specs["make"] = "Mazda"
            ctx.specs["model"] = "MX-5 Miata"
            ctx.synonyms.extend(["MX-5", "Mazda"])
            if "na" in ctx.token_set:
                ctx.specs["chassis"] = "NA"
                ctx.specs["years"] = "1990-1997"
                ctx.synonyms.extend(["NA", "1990-1997"])
            elif "nb" in ctx.token_set:
                ctx.specs["chassis"] = "NB"
                ctx.specs["years"] = "1999-2005"
                ctx.synonyms.extend(["NB", "1999-2005"])

        if "hardtop" in ctx.lower or "hardtops" in ctx.lower:
            ctx.specs["item_type"] = "hardtop"
            ctx.include_keywords.append("hardtop")
            ctx.exclude_keywords.extend(_HARDTOP_EXCLUDES)
            ctx.local_pickup_preferred = True
        elif any(
            bulky in ctx.lower for bulky in ("bumper", "fender", "hood", "door", "engine", "seat")
        ):
            ctx.local_pickup_preferred = True

        for tok in ("miata", "hardtop"):
            if tok in ctx.lower and tok not in ctx.include_keywords:
                ctx.include_keywords.append(tok)

        return True


class FallbackKeywordsRule:
    """Populates meaningful include keywords for general queries without domain rules."""

    name = "fallback_keywords"
    order = 90

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def apply(self, ctx: NormalizationContext) -> bool:
        if ctx.include_keywords:
            return False
        ctx.include_keywords = [
            t for t in ctx.tokens if len(t) >= 2 and t not in {"the", "for", "and"}
        ]
        return bool(ctx.include_keywords)


class QueryNormalizer:
    """Ordered, configurable rules pipeline that parses freeform text into `SearchSpec`."""

    def __init__(
        self,
        rules_config: RulesConfig | None = None,
        rules: list[NormalizationRule] | None = None,
    ) -> None:
        cfg = rules_config or RulesConfig()
        default_rules: list[NormalizationRule] = [
            PartNumberRule(enabled=cfg.enable_part_number_rule),
            PcHardwareSpecRule(enabled=cfg.enable_pc_hardware_rule),
            ApparelSpecRule(enabled=cfg.enable_apparel_rule),
            AutoPartsRule(enabled=cfg.enable_auto_parts_rule),
            FallbackKeywordsRule(enabled=True),
        ]
        self._rules = sorted(rules if rules is not None else default_rules, key=lambda r: r.order)

    @property
    def rules(self) -> list[NormalizationRule]:
        """Inspect the active ordered normalization pipeline."""
        return list(self._rules)

    def normalize(self, raw_query: str) -> SearchSpec:
        """Run all enabled normalization rules in ascending `order`."""
        cleaned = " ".join(raw_query.strip().split())
        lower = cleaned.lower()
        tokens = re.findall(r"[a-z0-9'-]+", lower)

        ctx = NormalizationContext(
            raw_query=raw_query.strip(),
            cleaned_query=cleaned,
            lower=lower,
            tokens=tokens,
            token_set=set(tokens),
        )

        for rule in self._rules:
            if not rule.enabled:
                continue
            if rule.apply(ctx):
                ctx.matched_rules.append(rule.name)

        return SearchSpec(
            raw_query=ctx.raw_query,
            normalized_query=ctx.cleaned_query,
            category=ctx.category,
            part_numbers=ctx.part_numbers,
            specs=ctx.specs,
            include_keywords=list(dict.fromkeys(ctx.include_keywords)),
            exclude_keywords=sorted(set(ctx.exclude_keywords)),
            synonyms=list(dict.fromkeys(ctx.synonyms)),
            ebay_aspect_filters=ctx.aspect_filters,
            ebay_category_ids=list(dict.fromkeys(ctx.category_ids)),
            local_pickup_preferred=ctx.local_pickup_preferred,
            matched_rules=ctx.matched_rules,
        )
