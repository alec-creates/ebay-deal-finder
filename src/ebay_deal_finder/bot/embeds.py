"""Rich Discord embed builders for `/check` reports, watchlists, and deal alerts."""

from __future__ import annotations

import discord

from ebay_deal_finder.models import (
    AlertEvent,
    CheckReport,
    ConditionTier,
    DealVerdict,
    WatchConfig,
)

_VERDICT_COLORS: dict[DealVerdict, int] = {
    DealVerdict.STEAL: 0x16A34A,  # green
    DealVerdict.GOOD_DEAL: 0x2563EB,  # blue
    DealVerdict.FAIR: 0xD97706,  # amber
    DealVerdict.HIGH: 0xDC2626,  # red
}

_VERDICT_LABELS: dict[DealVerdict, str] = {
    DealVerdict.STEAL: "STEAL",
    DealVerdict.GOOD_DEAL: "GOOD DEAL",
    DealVerdict.FAIR: "FAIR",
    DealVerdict.HIGH: "HIGH",
}


def build_check_embeds(report: CheckReport) -> list[discord.Embed]:
    """Render a `CheckReport` into one or two Discord embeds."""
    top_verdict = report.scored_deals[0].verdict if report.scored_deals else DealVerdict.FAIR
    color = _VERDICT_COLORS.get(top_verdict, 0x3B82F6)

    embed = discord.Embed(
        title=f"eBay Deal Check: {report.spec.raw_query}",
        color=color,
        description=(
            f"Category: `{report.spec.category.value}` | "
            f"Location: ZIP `{report.zip_code}` ({report.radius_miles} mi radius) | "
            f"Providers: `{', '.join(report.providers_used)}`"
        ),
    )

    if report.spec.exclude_keywords:
        excludes_preview = ", ".join(f"-{kw}" for kw in report.spec.exclude_keywords[:10])
        embed.add_field(
            name="Auto-Normalized Filters",
            value=f"Excluded noise keywords: `{excludes_preview}`",
            inline=False,
        )

    # Sold Comps summary
    if report.comp_stats_by_condition:
        lines: list[str] = []
        for tier in (
            ConditionTier.NEW,
            ConditionTier.OPEN_BOX_REFURB,
            ConditionTier.USED,
            ConditionTier.FOR_PARTS,
        ):
            stats = report.comp_stats_by_condition.get(tier)
            if stats is None:
                continue
            fallback_note = " (active BIN fallback)" if stats.used_active_bin_fallback else ""
            lines.append(
                f"**{tier.value.replace('_', ' ').title()}** (n={stats.sample_size}, "
                f"{stats.confidence.value} conf{fallback_note}): "
                f"p25 **${stats.p25:.2f}** | median **${stats.p50:.2f}** | p75 **${stats.p75:.2f}**"
            )
        embed.add_field(
            name="Sold Comp Distribution (Landed Cost)",
            value="\n".join(lines)[:1024],
            inline=False,
        )
    else:
        embed.add_field(
            name="Sold Comp Distribution",
            value="No sold comps yet. Use `/import_comps` or set a manual max price with `/watch`.",
            inline=False,
        )

    # Top scored active listings
    if report.scored_deals:
        deal_lines: list[str] = []
        for deal in report.scored_deals[:5]:
            listing = deal.listing
            badge = _VERDICT_LABELS[deal.verdict]
            ship_str = (
                "Local pickup"
                if listing.local_pickup_only
                else (
                    "Free ship"
                    if listing.shipping_cost == 0
                    else f"+${listing.shipping_cost:.2f} ship"
                )
            )
            title_short = listing.title[:68] + "..." if len(listing.title) > 71 else listing.title
            link_part = (
                f"[{title_short}]({listing.item_web_url})" if listing.item_web_url else title_short
            )
            line = (
                f"**[{badge}]** {link_part}\n"
                f"Landed **${deal.landed_cost:.2f}** (${listing.effective_base_price:.2f} {ship_str}) | "
                f"{deal.discount_pct:+.1f}% vs median | Score **{deal.score:.0f}/100**"
            )
            if deal.auction_eval is not None:
                ae = deal.auction_eval
                line += (
                    f"\nAuction: {ae.minutes_remaining:.0f}m left ({listing.bid_count} bids) — "
                    f"**Max Recommended Bid: ${ae.max_recommended_bid:.2f}**"
                )
            if deal.warnings:
                line += f"\nWarning: {'; '.join(deal.warnings[:2])}"
            deal_lines.append(line)

        embed.add_field(
            name=f"Top Active Listings ({len(report.scored_deals)} matched)",
            value="\n\n".join(deal_lines)[:1024],
            inline=False,
        )
    else:
        embed.add_field(
            name="Active Listings",
            value="No qualifying active listings matched the current filters.",
            inline=False,
        )

    # Price-High guidance
    if report.price_high_tip is not None:
        tip = report.price_high_tip
        tip_text = f"{tip.summary}\n" + "\n".join(f"- {rec}" for rec in tip.recommendations[:3])
        embed.add_field(name="Price-High Guidance", value=tip_text[:1024], inline=False)

    # Alternatives
    if report.alternatives:
        alt_text = "\n".join(
            f"- **{alt.title}** (`{alt.query}`) — {alt.rationale}"
            for alt in report.alternatives[:3]
        )
        embed.add_field(name="Suggested Alternatives", value=alt_text[:1024], inline=False)

    # Category-routed external marketplace links
    if report.external_links:
        links_md = " | ".join(
            f"[{link.marketplace}]({link.url})" for link in report.external_links[:6]
        )
        embed.add_field(name="Check Other Marketplaces", value=links_md[:1024], inline=False)

    embed.set_footer(
        text="Alert-only deal finder — review listings on eBay before bidding or buying."
    )
    return [embed]


def build_alert_embed(event: AlertEvent) -> discord.Embed:
    """Render a scheduled BIN or ending-soon auction alert as a rich Discord embed."""
    deal = event.scored_deal
    listing = deal.listing
    badge = _VERDICT_LABELS[deal.verdict]

    if event.alert_type == "auction_urgent":
        header = f"URGENT AUCTION ENDING | {event.watch_query}"
        color = 0xEF4444
    elif event.alert_type == "auction_ending":
        header = f"AUCTION ENDING SOON | {event.watch_query}"
        color = 0xF59E0B
    else:
        header = f"[{badge}] NEW DEAL | {event.watch_query}"
        color = _VERDICT_COLORS.get(deal.verdict, 0x2563EB)

    embed = discord.Embed(
        title=header[:256],
        url=listing.item_web_url or None,
        description=f"**{listing.title}**",
        color=color,
    )

    ship_desc = (
        "Local Pickup Only"
        if listing.local_pickup_only
        else (
            "Free shipping"
            if listing.shipping_cost == 0
            else f"${listing.shipping_cost:.2f} shipping"
        )
    )
    embed.add_field(
        name="Landed Price",
        value=f"**${deal.landed_cost:.2f}** (${listing.effective_base_price:.2f} + {ship_desc})",
        inline=True,
    )
    embed.add_field(
        name="vs. Comps",
        value=(
            f"{deal.discount_pct:+.1f}% vs ${deal.median_price:.2f} median\n"
            f"Target <= ${deal.target_price:.2f} ({deal.confidence.value} conf)"
        ),
        inline=True,
    )
    embed.add_field(
        name="Deal Score",
        value=f"**{deal.score:.0f}/100** ({badge})",
        inline=True,
    )

    if event.price_drop_pct is not None:
        embed.add_field(
            name="Price Drop",
            value=f"Dropped **-{event.price_drop_pct:.1f}%** since last alert",
            inline=True,
        )

    if deal.auction_eval is not None:
        ae = deal.auction_eval
        embed.add_field(
            name="Auction Guidance (Alert-Only)",
            value=(
                f"Ends in **{ae.minutes_remaining:.0f} min** | {listing.bid_count} bids\n"
                f"**Max Recommended Bid: ${ae.max_recommended_bid:.2f}** "
                f"(keeps landed <= ${ae.target_deal_price:.2f})"
            ),
            inline=False,
        )

    embed.add_field(
        name="Seller & Condition",
        value=(
            f"Condition: `{listing.condition_tier.value}` | "
            f"Seller: `{listing.seller.username}` "
            f"({listing.seller.feedback_percentage:.1f}%, {listing.seller.feedback_score} feedback) | "
            f"Returns: `{'Yes' if listing.returns_accepted else 'No'}`"
        ),
        inline=False,
    )

    if deal.warnings:
        embed.add_field(
            name="Risk Flags",
            value="\n".join(f"- {w}" for w in deal.warnings),
            inline=False,
        )

    if event.external_links:
        links_md = " | ".join(f"[{link.marketplace}]({link.url})" for link in event.external_links)
        embed.add_field(name="Compare Elsewhere", value=links_md, inline=False)

    if listing.image_url:
        embed.set_thumbnail(url=listing.image_url)

    alert_id_part = f" | Alert #{event.alert_log_id}" if event.alert_log_id is not None else ""
    embed.set_footer(
        text=f"Watch #{event.watch_id}{alert_id_part} | Alert-only — never auto-bids or auto-buys."
    )
    return embed


def build_watch_list_embed(
    watches: list[WatchConfig],
    zip_code: str,
    radius_miles: int,
) -> discord.Embed:
    """Render the active watchlist summary."""
    embed = discord.Embed(
        title="Active eBay Watchlist",
        color=0x2563EB,
        description=f"Default location: ZIP `{zip_code}` ({radius_miles} mi radius)",
    )
    if not watches:
        embed.add_field(
            name="No active watches",
            value="Use `/watch <query>` to start monitoring deals and ending auctions.",
            inline=False,
        )
        return embed

    lines: list[str] = []
    for watch in watches:
        target = (
            f"manual <= ${watch.manual_max_landed:.2f}"
            if watch.manual_max_landed is not None
            else "auto (<= p25)"
        )
        excludes = (
            f" | excludes: `{', '.join(watch.exclude_keywords[:5])}`"
            if watch.exclude_keywords
            else ""
        )
        lines.append(
            f"**#{watch.id}** `{watch.raw_query}` — priority `{watch.priority.value}` | "
            f"target: {target} | ZIP `{watch.zip_code}` ({watch.radius_miles} mi){excludes}"
        )

    embed.add_field(name=f"Watches ({len(watches)})", value="\n".join(lines)[:1024], inline=False)
    return embed
