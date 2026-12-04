"""Ending-soon auction evaluation and Max Recommended Bid calculation."""

from __future__ import annotations

from datetime import UTC, datetime

from ebay_deal_finder.models import AuctionEvaluation, AuctionStage, Listing


def evaluate_auction(
    listing: Listing,
    comp_median: float,
    target_deal_price: float,
    now: datetime | None = None,
) -> AuctionEvaluation:
    """Evaluate an active auction's actionability and compute Max Recommended Bid.

    Strictly alert-only: computes guidance for human decision-making and never places bids.
    """
    reference_now = now or datetime.now(UTC)
    shipping = 0.0 if listing.local_pickup_only else listing.shipping_cost
    current_bid = listing.current_bid if listing.current_bid is not None else listing.price
    landed_bid = round(current_bid + shipping, 2)
    max_recommended_bid = max(0.0, round(target_deal_price - shipping, 2))

    if listing.item_end_date is None:
        return AuctionEvaluation(
            stage=AuctionStage.IGNORE,
            minutes_remaining=9999.0,
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason="Auction end date unavailable.",
            should_alert=False,
        )

    end_dt = (
        listing.item_end_date
        if listing.item_end_date.tzinfo
        else listing.item_end_date.replace(tzinfo=UTC)
    )
    minutes_remaining = (end_dt - reference_now).total_seconds() / 60.0

    if minutes_remaining <= 0:
        return AuctionEvaluation(
            stage=AuctionStage.IGNORE,
            minutes_remaining=0.0,
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason="Auction already ended.",
            should_alert=False,
        )

    if listing.reserve_price_met is False:
        return AuctionEvaluation(
            stage=AuctionStage.IGNORE,
            minutes_remaining=round(minutes_remaining, 1),
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason="Reserve price not yet met.",
            should_alert=False,
        )

    # > 2 hours remaining: ignore unless 0 bids on local-pickup or Buy It Now is attached
    if minutes_remaining > 120.0:
        if (listing.bid_count == 0 and listing.local_pickup_only) or listing.has_buy_it_now:
            return AuctionEvaluation(
                stage=AuctionStage.TRACK,
                minutes_remaining=round(minutes_remaining, 1),
                current_landed_bid=landed_bid,
                target_deal_price=round(target_deal_price, 2),
                max_recommended_bid=max_recommended_bid,
                reason="Early auction worth tracking (zero-bid local pickup or BIN option).",
                should_alert=False,
            )
        return AuctionEvaluation(
            stage=AuctionStage.IGNORE,
            minutes_remaining=round(minutes_remaining, 1),
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason="More than 2 hours remaining — early bid not yet predictive.",
            should_alert=False,
        )

    # 30-120 minutes left: enter fast COMPACT poll queue if landed bid <= 0.75 * p50
    if minutes_remaining > 30.0:
        if comp_median > 0 and landed_bid <= 0.75 * comp_median:
            return AuctionEvaluation(
                stage=AuctionStage.FAST_POLL,
                minutes_remaining=round(minutes_remaining, 1),
                current_landed_bid=landed_bid,
                target_deal_price=round(target_deal_price, 2),
                max_recommended_bid=max_recommended_bid,
                reason="Under 75% of median with 30-120m left — queued for fast COMPACT refresh.",
                should_alert=False,
            )
        return AuctionEvaluation(
            stage=AuctionStage.IGNORE,
            minutes_remaining=round(minutes_remaining, 1),
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason="Current bid already above 75% of median with >30m left.",
            should_alert=False,
        )

    # < 30 minutes left: tighten threshold to 0.70 * p50 if active bidding war (bid_count >= 8)
    ratio_limit = 0.70 if listing.bid_count >= 8 else 0.80
    qualifies = (comp_median > 0 and landed_bid <= ratio_limit * comp_median) and (
        landed_bid <= target_deal_price
    )

    if minutes_remaining <= 10.0:
        if qualifies:
            return AuctionEvaluation(
                stage=AuctionStage.URGENT_ALERT,
                minutes_remaining=round(minutes_remaining, 1),
                current_landed_bid=landed_bid,
                target_deal_price=round(target_deal_price, 2),
                max_recommended_bid=max_recommended_bid,
                reason=(
                    f"Urgent: {minutes_remaining:.0f}m left at ${landed_bid:.2f} landed "
                    f"(bid up to ${max_recommended_bid:.2f} to stay in deal range)."
                ),
                should_alert=True,
            )
        return AuctionEvaluation(
            stage=AuctionStage.IGNORE,
            minutes_remaining=round(minutes_remaining, 1),
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason="Final 10m bid exceeded deal threshold.",
            should_alert=False,
        )

    # 10-30 minutes remaining
    if qualifies:
        return AuctionEvaluation(
            stage=AuctionStage.ACTIONABLE_ALERT,
            minutes_remaining=round(minutes_remaining, 1),
            current_landed_bid=landed_bid,
            target_deal_price=round(target_deal_price, 2),
            max_recommended_bid=max_recommended_bid,
            reason=(
                f"Ending in {minutes_remaining:.0f}m at ${landed_bid:.2f} landed "
                f"(bid up to ${max_recommended_bid:.2f} to stay in Good Deal range)."
            ),
            should_alert=True,
        )

    return AuctionEvaluation(
        stage=AuctionStage.IGNORE,
        minutes_remaining=round(minutes_remaining, 1),
        current_landed_bid=landed_bid,
        target_deal_price=round(target_deal_price, 2),
        max_recommended_bid=max_recommended_bid,
        reason="Current bid above actionable auction threshold.",
        should_alert=False,
    )
