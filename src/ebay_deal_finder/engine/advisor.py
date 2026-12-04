"""Deterministic market intelligence advisor: price-high tips, alternatives, and external links."""

from __future__ import annotations

from urllib.parse import quote_plus

from ebay_deal_finder.models import (
    AlternativeSuggestion,
    Category,
    CompStats,
    ConditionTier,
    ExternalLink,
    PriceHighTip,
    ScoredDeal,
    SearchSpec,
)


class MarketAdvisor:
    """Generates rule-based price-high tips, substitute suggestions, and category-routed links."""

    def build_price_high_tip(
        self,
        scored_deals: list[ScoredDeal],
        stats_by_condition: dict[ConditionTier, CompStats],
    ) -> PriceHighTip | None:
        """Detect when the active BIN floor exceeds 1.15x sold median and explain next steps."""
        bin_deals = [d for d in scored_deals if d.listing.has_buy_it_now]
        if not bin_deals:
            return None

        cheapest_bin = min(bin_deals, key=lambda d: d.landed_cost)
        primary_stats = (
            stats_by_condition.get(cheapest_bin.listing.condition_tier)
            or stats_by_condition.get(ConditionTier.USED)
            or next(iter(stats_by_condition.values()), None)
        )
        if primary_stats is None or primary_stats.p50 <= 0:
            return None

        active_floor = cheapest_bin.landed_cost
        if active_floor <= 1.15 * primary_stats.p50:
            return None

        premium_pct = round(((active_floor - primary_stats.p50) / primary_stats.p50) * 100.0, 1)
        p40_estimate = round(primary_stats.p25 + 0.6 * (primary_stats.p50 - primary_stats.p25), 2)

        best_offer_candidates: list[dict[str, object]] = []
        for deal in sorted(bin_deals, key=lambda d: d.landed_cost):
            if deal.listing.accepts_best_offer:
                suggested_offer = round(min(0.85 * deal.listing.price, p40_estimate), 2)
                best_offer_candidates.append(
                    {
                        "title": deal.listing.title,
                        "ask": deal.listing.price,
                        "shipping": deal.listing.shipping_cost,
                        "suggested_offer": max(1.0, suggested_offer),
                        "url": deal.listing.item_web_url,
                    }
                )
            if len(best_offer_candidates) >= 3:
                break

        recommendations = [
            f"Wait & watch: set a `/watch` alert targeting <= ${primary_stats.p25:.2f} landed.",
            "Check ending-soon auctions where bids often clear closer to p25-p50.",
            "Broaden to adjacent condition tiers (e.g., Open-Box / Used) or widen pickup radius.",
        ]
        if best_offer_candidates:
            top = best_offer_candidates[0]
            recommendations.insert(
                0,
                f"Try Best Offer: open around ${top['suggested_offer']:.2f} "
                f"(~85% of ask or p40 comp benchmark) on listings accepting offers.",
            )

        summary = (
            f"Cheapest active Buy It Now is ${active_floor:.2f} landed (+{premium_pct:.1f}% above "
            f"the ${primary_stats.p50:.2f} median across {primary_stats.sample_size} sold comps) "
            "— current supply is thin."
        )

        return PriceHighTip(
            active_floor=active_floor,
            comp_median=primary_stats.p50,
            premium_pct=premium_pct,
            sample_size=primary_stats.sample_size,
            summary=summary,
            recommendations=recommendations,
            best_offer_candidates=best_offer_candidates,
        )

    def suggest_alternatives(self, spec: SearchSpec) -> list[AlternativeSuggestion]:
        """Generate 2-4 concrete substitute items via deterministic category rules."""
        suggestions: list[AlternativeSuggestion] = []
        lower = spec.normalized_query.lower()

        if spec.category == Category.PC_HARDWARE and spec.specs.get("generation") == "DDR5":
            cap = spec.specs.get("capacity", "32GB")
            speed = spec.specs.get("speed", "6000")
            cl = spec.specs.get("latency", "CL30")
            suggestions.extend(
                [
                    AlternativeSuggestion(
                        title=f"G.SKILL Flare X5 / Trident Z5 {cap} DDR5-{speed} {cl}",
                        query=f"G.SKILL {cap} DDR5 {speed} {cl}",
                        rationale="Hynix A/M-die equivalent kit with strong resale liquidity.",
                    ),
                    AlternativeSuggestion(
                        title=f"TeamGroup T-Create Expert {cap} DDR5-{speed} {cl}",
                        query=f"TeamGroup T-Create {cap} DDR5 {speed} {cl}",
                        rationale="Often undercuts flagship RGB kits with identical timings.",
                    ),
                    AlternativeSuggestion(
                        title=f"Corsair Vengeance {cap} DDR5-{speed} CL36",
                        query=f"Corsair Vengeance {cap} DDR5 {speed} CL36",
                        rationale="Slightly looser CAS latency but frequently 15-20% cheaper used.",
                    ),
                ]
            )

        elif spec.category == Category.AUTO_PARTS and "hardtop" in lower and "miata" in lower:
            suggestions.extend(
                [
                    AlternativeSuggestion(
                        title="NB Miata OEM Hardtop (1999-2005)",
                        query="NB Miata OEM hardtop",
                        rationale="Fits NA Miata chassis directly; same mounting geometry.",
                    ),
                    AlternativeSuggestion(
                        title="NA Miata Hardtop Needing Paint / Respray",
                        query="NA Miata OEM hardtop primer OR needs paint",
                        rationale="Structurally intact tops with faded paint trade $200-$400 lower.",
                    ),
                    AlternativeSuggestion(
                        title="Treasure Coast / CCP Lightweight Hardtop",
                        query="Miata lightweight fiberglass hardtop",
                        rationale="Aftermarket track-oriented alternative if OEM prices spike.",
                    ),
                ]
            )

        elif spec.category == Category.APPAREL and "atom" in lower:
            size = spec.specs.get("size", "M")
            suggestions.extend(
                [
                    AlternativeSuggestion(
                        title=f"Patagonia Nano-Air Jacket Size {size}",
                        query=f"Patagonia Nano Air jacket {size}",
                        rationale="Comparable breathable synthetic midlayer with lower resale premium.",
                    ),
                    AlternativeSuggestion(
                        title=f"Arc'teryx Atom Hoody (2023+ renamed Atom LT) Size {size}",
                        query=f"Arc'teryx Atom Hoody {size}",
                        rationale="Arc'teryx dropped the 'LT' suffix on newer runs; same core jacket.",
                    ),
                    AlternativeSuggestion(
                        title=f"Outdoor Research Shadow Insulated Hoodie Size {size}",
                        query=f"Outdoor Research Shadow Insulated Hoodie {size}",
                        rationale="Budget-friendly breathable active insulation substitute.",
                    ),
                ]
            )

        return suggestions[:4]

    def build_external_links(
        self,
        spec: SearchSpec,
        zip_code: str = "42001",
        radius_miles: int = 20,
    ) -> list[ExternalLink]:
        """Build pre-filled, parameter-encoded search links routed by product category."""
        q = quote_plus(spec.normalized_query)
        category = spec.category

        if category == Category.AUTO_PARTS:
            links = [
                ExternalLink(
                    marketplace="RockAuto",
                    url=f"https://www.rockauto.com/en/partsearch/?partnum={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="FCP Euro",
                    url=f"https://www.fcpeuro.com/Parts/?keywords={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Car-Part.com",
                    url="https://www.car-part.com/",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Facebook Marketplace",
                    url=f"https://www.facebook.com/marketplace/search/?query={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Craigslist",
                    url=f"https://www.craigslist.org/search/pta?query={q}&postal={zip_code}&search_distance={radius_miles}",
                    category=category,
                ),
            ]
            if "miata" in spec.normalized_query.lower() or "mx-5" in spec.normalized_query.lower():
                links.append(
                    ExternalLink(
                        marketplace="Miata.net Classifieds",
                        url=f"https://forum.miata.net/vb/search.php?q={q}",
                        category=category,
                    )
                )
            return links

        if category == Category.APPAREL:
            return [
                ExternalLink(
                    marketplace="Grailed",
                    url=f"https://www.grailed.com/shop?query={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Poshmark",
                    url=f"https://poshmark.com/search?query={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Depop",
                    url=f"https://www.depop.com/search/?q={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Mercari",
                    url=f"https://www.mercari.com/search/?keyword={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Geartrade",
                    url=f"https://www.geartrade.com/search?q={q}",
                    category=category,
                ),
            ]

        if category == Category.PC_HARDWARE:
            return [
                ExternalLink(
                    marketplace="PCPartPicker",
                    url=f"https://pcpartpicker.com/search/?q={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Amazon",
                    url=f"https://www.amazon.com/s?k={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Keepa (Amazon Price History)",
                    url=f"https://keepa.com/#!search/1-{q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Newegg",
                    url=f"https://www.newegg.com/p/pl?d={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Micro Center",
                    url=f"https://www.microcenter.com/search/search_results.aspx?Ntt={q}",
                    category=category,
                ),
                ExternalLink(
                    marketplace="Reddit r/hardwareswap",
                    url=f"https://www.reddit.com/r/hardwareswap/search/?q={q}&restrict_sr=1&sort=new",
                    category=category,
                ),
            ]

        return [
            ExternalLink(
                marketplace="Facebook Marketplace",
                url=f"https://www.facebook.com/marketplace/search/?query={q}",
                category=category,
            ),
            ExternalLink(
                marketplace="Mercari",
                url=f"https://www.mercari.com/search/?keyword={q}",
                category=category,
            ),
            ExternalLink(
                marketplace="OfferUp",
                url=f"https://offerup.com/search?q={q}",
                category=category,
            ),
            ExternalLink(
                marketplace="Google Shopping",
                url=f"https://www.google.com/search?tbm=shop&q={q}",
                category=category,
            ),
        ]
