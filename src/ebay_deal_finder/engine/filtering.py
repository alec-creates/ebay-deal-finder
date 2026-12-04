"""Ordered, configurable comparable-matching and noise-filtering rule pipeline."""

from __future__ import annotations

import re
from typing import Protocol

from ebay_deal_finder.config import RulesConfig
from ebay_deal_finder.models import Category, ConditionTier, Listing, SearchSpec, SoldComp

_HARD_EXCLUDE_PHRASES = (
    "box only",
    "empty box",
    "retail box only",
    "manual only",
    "photo only",
    "read description only",
    "lot of ",
    "bulk lot",
    "wholesale lot",
    "dummy unit",
    "display model only",
)
_BUNDLE_MULTIPLIER_RE = re.compile(
    r"(?:\blot\s+of\s+\d+\b|\b\d+\s*pack\s+lot\b|\bpack\s+of\s+[2-9]\b"
    r"|\b(?:qty|quantity)\s*[:=]?\s*[2-9]\b|\(\s*x[2-9]\s*\)"
    r"|\bx[2-9]\s+(?:bundle|lot|pack|units?|pcs|pieces)\b)",
    re.IGNORECASE,
)
_FOR_PARTS_CUES = (
    "for parts",
    "not working",
    "broken",
    "defective",
    "untested",
    "parts only",
    "salvage",
    "dead",
)
_CAPACITY_RE = re.compile(r"\b(\d{1,3})\s*gb\b", re.IGNORECASE)
_APPAREL_SIZE_PATTERNS: dict[str, re.Pattern[str]] = {
    "XS": re.compile(r"\b(?:xs|x-small|extra\s+small)\b", re.IGNORECASE),
    "S": re.compile(r"\b(?:small|size\s+s|men'?s?\s+s)\b", re.IGNORECASE),
    "M": re.compile(r"\b(?:medium|med|size\s+m|men'?s?\s+m|\bm\b)\b", re.IGNORECASE),
    "L": re.compile(r"\b(?:large|size\s+l|men'?s?\s+l)\b", re.IGNORECASE),
    "XL": re.compile(r"\b(?:xl|x-large|extra\s+large)\b", re.IGNORECASE),
    "XXL": re.compile(r"\b(?:xxl|2xl|xx-large)\b", re.IGNORECASE),
}

_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "used",
    "new",
    "oem",
    "genuine",
    "factory",
    "shipping",
    "free",
    "fast",
    "local",
    "pickup",
    "only",
    "tested",
    "clean",
    "great",
    "good",
    "condition",
}


def normalize_condition_tier(
    condition_raw: str | None = None,
    condition_id: str | None = None,
    title: str = "",
) -> ConditionTier:
    """Map eBay condition IDs, raw labels, and title cues into 4 strict buckets.

    Guarantees `For Parts / Not Working` items are never mixed into `Used`.
    """
    title_lower = title.lower()
    raw_lower = (condition_raw or "").lower()

    if condition_id == "7000" or any(cue in raw_lower for cue in ("parts", "not working")):
        return ConditionTier.FOR_PARTS
    if any(cue in title_lower for cue in _FOR_PARTS_CUES):
        return ConditionTier.FOR_PARTS

    if condition_id in {"1000", "1750"} or raw_lower in {"new", "brand new", "new with tags"}:
        return ConditionTier.NEW
    if "brand new" in title_lower or "new sealed" in title_lower or "bnib" in title_lower:
        return ConditionTier.NEW

    if condition_id in {"1500", "2000", "2010", "2020", "2030", "2500"} or any(
        term in raw_lower for term in ("open box", "refurb", "remanufactur", "like new")
    ):
        return ConditionTier.OPEN_BOX_REFURB

    return ConditionTier.USED


def _tokenize(text: str) -> set[str]:
    normalized = text.lower().replace("'", "")
    raw_tokens = re.findall(r"[a-z0-9]+", normalized)
    return {t for t in raw_tokens if len(t) >= 2 and t not in _STOPWORDS}


class CompFilterRule(Protocol):
    """Protocol for an ordered comparable-matching exclusion rule."""

    name: str
    order: int
    enabled: bool

    def check_exclude(
        self,
        title: str,
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        """Return `(excluded, reason)`."""
        ...


class HardExcludePhraseRule:
    """Drops empty boxes, manuals, dummy units, and wholesale lots."""

    name = "hard_exclude_phrases"
    order = 10

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def check_exclude(
        self,
        title: str,
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        del spec, extra_excludes
        lower = title.lower()
        for phrase in _HARD_EXCLUDE_PHRASES:
            if phrase in lower:
                return True, f"hard_exclude:{phrase}"
        return False, None


class BundleLotRule:
    """Drops multi-unit bundles and lots (without misclassifying model names like Flare X5)."""

    name = "bundle_and_lot_filter"
    order = 20

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def check_exclude(
        self,
        title: str,
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        del spec, extra_excludes
        if _BUNDLE_MULTIPLIER_RE.search(title.lower()):
            return True, "hard_exclude:bundle_or_lot"
        return False, None


class NegativeKeywordRule:
    """Drops listings matching spec-derived or user-configured negative keywords."""

    name = "negative_keywords"
    order = 30

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def check_exclude(
        self,
        title: str,
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        lower = title.lower()
        combined = list(spec.exclude_keywords) + list(extra_excludes or [])
        for kw in combined:
            kw_clean = kw.strip().lower()
            if not kw_clean:
                continue
            if re.search(rf"\b{re.escape(kw_clean)}s?\b", lower):
                return True, f"negative_keyword:{kw_clean}"
        return False, None


class SpecMismatchRule:
    """Drops listings whose parsed technical or size specs conflict with the SearchSpec."""

    name = "spec_mismatch_filter"
    order = 40

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def check_exclude(
        self,
        title: str,
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        del extra_excludes
        lower = title.lower()

        if spec.category == Category.PC_HARDWARE:
            if target_cap := spec.specs.get("capacity"):
                found_caps = {f"{m}GB" for m in _CAPACITY_RE.findall(lower)}
                if found_caps and target_cap not in found_caps:
                    kit = spec.specs.get("kit", "").lower()
                    if not (kit and kit in lower):
                        return True, f"spec_mismatch:capacity({','.join(sorted(found_caps))})"

            if (
                (target_cl := spec.specs.get("latency"))
                and (found_cls := {m.upper() for m in re.findall(r"\bcl\d{2}\b", lower)})
                and target_cl not in found_cls
            ):
                return True, f"spec_mismatch:latency({','.join(sorted(found_cls))})"

        elif spec.category == Category.APPAREL and (target_size := spec.specs.get("size")):
            matched_sizes = {
                sz for sz, pattern in _APPAREL_SIZE_PATTERNS.items() if pattern.search(lower)
            }
            if matched_sizes and target_size not in matched_sizes:
                return True, f"spec_mismatch:size({','.join(sorted(matched_sizes))})"

        return False, None


class CompFilter:
    """Ordered comparable-matching pipeline: exclusion rules -> condition bucket -> similarity gate."""

    def __init__(
        self,
        rules_config: RulesConfig | None = None,
        rules: list[CompFilterRule] | None = None,
        min_similarity: float | None = None,
    ) -> None:
        cfg = rules_config or RulesConfig()
        default_rules: list[CompFilterRule] = [
            HardExcludePhraseRule(enabled=True),
            BundleLotRule(enabled=cfg.enable_bundle_lot_filter),
            NegativeKeywordRule(enabled=True),
            SpecMismatchRule(enabled=cfg.enable_spec_mismatch_filter),
        ]
        self._rules = sorted(rules if rules is not None else default_rules, key=lambda r: r.order)
        self._min_similarity = min_similarity if min_similarity is not None else cfg.min_similarity

    @property
    def rules(self) -> list[CompFilterRule]:
        return list(self._rules)

    def is_hard_excluded(
        self,
        title: str,
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        """Run ordered exclusion rules; return `(True, reason)` on the first match."""
        for rule in self._rules:
            if not rule.enabled:
                continue
            excluded, reason = rule.check_exclude(title, spec, extra_excludes=extra_excludes)
            if excluded:
                return True, reason
        return False, None

    def similarity_score(self, title: str, spec: SearchSpec) -> float:
        """Compute deterministic token + part-number + spec overlap similarity in [0.0, 1.0]."""
        lower = title.lower()

        if spec.part_numbers:
            compact_title = re.sub(r"[^a-z0-9]", "", lower)
            for pn in spec.part_numbers:
                compact_pn = re.sub(r"[^a-z0-9]", "", pn.lower())
                if compact_pn and compact_pn in compact_title:
                    return 0.95

        query_tokens = _tokenize(spec.normalized_query)
        if spec.category == Category.APPAREL:
            query_tokens.discard("size")
        title_tokens = _tokenize(title)

        if not query_tokens:
            return 1.0

        synonym_tokens = _tokenize(" ".join(spec.synonyms))
        matched = len(query_tokens & title_tokens)
        synonym_bonus = 0.1 * len(synonym_tokens & title_tokens)
        base_overlap = matched / len(query_tokens)

        spec_hits = 0
        spec_total = 0
        for key, val in spec.specs.items():
            if key in {"size_long", "ecc", "form_factor", "vehicle", "years", "make", "model"}:
                continue
            spec_total += 1
            if val.lower().replace("'", "") in lower.replace("'", "") or (
                key == "size" and spec.specs.get("size_long", "").lower() in lower
            ):
                spec_hits += 1

        spec_ratio = (spec_hits / spec_total) if spec_total > 0 else base_overlap
        combined = min(1.0, 0.6 * base_overlap + 0.4 * spec_ratio + min(0.15, synonym_bonus))
        return round(combined, 3)

    def filter_comps(
        self,
        comps: list[SoldComp],
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
    ) -> list[SoldComp]:
        """Filter sold comps deterministically using exclusion rules and similarity gate."""
        accepted: list[SoldComp] = []
        for comp in comps:
            excluded, _ = self.is_hard_excluded(comp.title, spec, extra_excludes=extra_excludes)
            if excluded:
                continue
            normalized_tier = normalize_condition_tier(
                condition_raw=comp.condition_tier.value,
                title=comp.title,
            )
            cleaned_comp = comp.model_copy(update={"condition_tier": normalized_tier})
            if self.similarity_score(cleaned_comp.title, spec) < self._min_similarity:
                continue
            accepted.append(cleaned_comp)
        return accepted

    def filter_listings(
        self,
        listings: list[Listing],
        spec: SearchSpec,
        extra_excludes: list[str] | None = None,
        allowed_conditions: list[ConditionTier] | None = None,
    ) -> list[tuple[Listing, float]]:
        """Filter active listings and return `(listing, similarity_score)` pairs."""
        results: list[tuple[Listing, float]] = []
        allowed_set = set(allowed_conditions) if allowed_conditions else None

        for listing in listings:
            excluded, _ = self.is_hard_excluded(listing.title, spec, extra_excludes=extra_excludes)
            if excluded:
                continue

            tier = normalize_condition_tier(
                condition_raw=listing.condition_raw,
                condition_id=listing.condition_id,
                title=listing.title,
            )
            normalized_listing = listing.model_copy(update={"condition_tier": tier})

            if allowed_set is not None and tier not in allowed_set:
                continue

            sim = self.similarity_score(normalized_listing.title, spec)
            if sim < self._min_similarity:
                continue

            results.append((normalized_listing, sim))

        return results
