"""Tests for ending-soon auction evaluation and the ordered AlertTriggerPipeline."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ebay_deal_finder.engine.auction import evaluate_auction
from ebay_deal_finder.engine.rules import AlertTriggerContext, AlertTriggerPipeline
from ebay_deal_finder.models import (
    AuctionStage,
    BuyingOption,
    ConfidenceLevel,
    DealVerdict,
    Listing,
    ScoredDeal,
)


def _make_auction(
    *,
    now: datetime,
    ends_in_min: float,
    bid: float,
    shipping: float = 18.0,
    bid_count: int = 3,
    reserve_met: bool | None = True,
    local_pickup: bool = False,
) -> Listing:
    return Listing(
        item_id="auc-1",
        title="Test Auction Item",
        price=bid,
        current_bid=bid,
        shipping_cost=shipping,
        buying_options=[BuyingOption.AUCTION],
        bid_count=bid_count,
        reserve_price_met=reserve_met,
        item_end_date=now + timedelta(minutes=ends_in_min),
        local_pickup_only=local_pickup,
    )


def test_auction_windows_and_max_recommended_bid() -> None:
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    comp_median = 235.0
    target_deal = 200.0  # Max recommended bid should be 200 - 18 = $182

    # > 2 hours left with bids -> IGNORE
    early = _make_auction(now=now, ends_in_min=180, bid=100.0, bid_count=2)
    assert evaluate_auction(early, comp_median, target_deal, now=now).stage == AuctionStage.IGNORE

    # > 2 hours left, 0 bids, local pickup -> TRACK
    local_zero = _make_auction(
        now=now, ends_in_min=200, bid=100.0, shipping=0.0, bid_count=0, local_pickup=True
    )
    assert (
        evaluate_auction(local_zero, comp_median, target_deal, now=now).stage == AuctionStage.TRACK
    )

    # 30-120 min left & landed <= 0.75 * p50 -> FAST_POLL
    mid = _make_auction(now=now, ends_in_min=55, bid=142.0, shipping=18.0)
    ev_mid = evaluate_auction(mid, comp_median, target_deal, now=now)
    assert ev_mid.stage == AuctionStage.FAST_POLL
    assert ev_mid.max_recommended_bid == 182.0
    assert ev_mid.should_alert is False

    # 10-30 min left & landed <= 0.80 * p50 -> ACTIONABLE_ALERT
    actionable = _make_auction(now=now, ends_in_min=20, bid=142.0, shipping=18.0, bid_count=4)
    ev_act = evaluate_auction(actionable, comp_median, target_deal, now=now)
    assert ev_act.stage == AuctionStage.ACTIONABLE_ALERT
    assert ev_act.should_alert is True
    assert ev_act.max_recommended_bid == 182.0

    # High bidding war (bid_count >= 8) tightens cutoff to 0.70 * p50 (164.5)
    bidding_war = _make_auction(now=now, ends_in_min=18, bid=155.0, shipping=18.0, bid_count=9)
    assert (
        evaluate_auction(bidding_war, comp_median, target_deal, now=now).stage
        == AuctionStage.IGNORE
    )

    # < 10 min left -> URGENT_ALERT
    urgent = _make_auction(now=now, ends_in_min=7, bid=142.0, shipping=18.0, bid_count=3)
    ev_urg = evaluate_auction(urgent, comp_median, target_deal, now=now)
    assert ev_urg.stage == AuctionStage.URGENT_ALERT
    assert ev_urg.should_alert is True

    # Reserve not met -> IGNORE
    unmet = _make_auction(now=now, ends_in_min=8, bid=100.0, reserve_met=False)
    assert evaluate_auction(unmet, comp_median, target_deal, now=now).stage == AuctionStage.IGNORE


def test_alert_trigger_pipeline_quiet_hours_and_radius() -> None:
    pipeline = AlertTriggerPipeline()
    listing = Listing(item_id="i1", title="Test", price=80.0)

    good_deal = ScoredDeal(
        listing=listing,
        landed_cost=80.0,
        discount_pct=20.0,
        score=82.0,
        verdict=DealVerdict.GOOD_DEAL,
        target_price=85.0,
        median_price=100.0,
        confidence=ConfidenceLevel.HIGH,
        similarity_score=0.9,
    )
    steal_deal = good_deal.model_copy(update={"verdict": DealVerdict.STEAL, "score": 96.0})
    far_deal = steal_deal.model_copy(update={"is_local_pickup_within_radius": False})

    # Good deal suppressed during quiet hours
    dec_quiet = pipeline.evaluate(
        AlertTriggerContext(scored_deal=good_deal, alert_type="bin_deal", is_quiet_hours=True)
    )
    assert dec_quiet.should_trigger is False
    assert dec_quiet.blocked_by == "quiet_hours_guard"

    # Steal bypasses quiet hours
    dec_steal = pipeline.evaluate(
        AlertTriggerContext(scored_deal=steal_deal, alert_type="bin_deal", is_quiet_hours=True)
    )
    assert dec_steal.should_trigger is True
    assert "quiet_hours_guard" in dec_steal.passed_rules

    # Out-of-radius local pickup blocked even for a steal
    dec_far = pipeline.evaluate(
        AlertTriggerContext(scored_deal=far_deal, alert_type="bin_deal", is_quiet_hours=False)
    )
    assert dec_far.should_trigger is False
    assert dec_far.blocked_by == "local_pickup_radius"
