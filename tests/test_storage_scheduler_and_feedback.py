"""Tests for SQLite persistence, dedup, observe-to-end comps, scheduler, and ML feedback log."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from ebay_deal_finder.config import Settings
from ebay_deal_finder.models import (
    AlertEvent,
    AlertOutcome,
    BuyingOption,
    FeedbackVote,
    Listing,
    WatchPriority,
)
from ebay_deal_finder.providers.ebay_browse import MockEbayBrowseClient
from ebay_deal_finder.providers.sold_comps import (
    CompositeSoldCompsProvider,
    ManualImportSoldCompsProvider,
    MockSoldCompsProvider,
    ObserveToEndSoldCompsProvider,
)
from ebay_deal_finder.scheduler.engine import DealScheduler
from ebay_deal_finder.service import DealFinderService
from ebay_deal_finder.storage.repository import DatabaseRepository


def test_sqlite_wal_location_defaults_dedup_and_observe_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    repo = DatabaseRepository(db_file)
    repo.init_db()

    # Default location matches Alec's defaults (42001, 20 mi) and is adjustable at runtime
    assert repo.get_location_defaults() == ("42001", 20)
    repo.set_location_defaults("37201", 50)
    assert repo.get_location_defaults() == ("37201", 50)

    # Dedup & >= 8% price drop re-alerting
    eligible, drop = repo.check_alert_eligibility(1, "item-1", 100.0, "bin_deal")
    assert eligible is True and drop is None
    repo.record_alert(1, "item-1", 100.0, "bin_deal")

    # Small 5% drop does not re-alert
    eligible_small, _ = repo.check_alert_eligibility(1, "item-1", 95.0, "bin_deal")
    assert eligible_small is False

    # 10% drop (>= 8%) DOES re-alert
    eligible_big, drop_pct = repo.check_alert_eligibility(1, "item-1", 90.0, "bin_deal")
    assert eligible_big is True and drop_pct == 10.0

    # Snooze suppresses alerts
    repo.snooze_item(1, "item-1", hours=24)
    assert repo.check_alert_eligibility(1, "item-1", 50.0, "bin_deal")[0] is False

    # Observe-to-end promotes ended auctions with bids into sold_comps (`source="observed"`)
    past = datetime.now(UTC) - timedelta(minutes=5)
    ended_listing = Listing(
        item_id="auc-ended",
        title="Mazda NA01-R1-810 OEM Latch",
        price=78.0,
        current_bid=78.0,
        shipping_cost=7.0,
        buying_options=[BuyingOption.AUCTION],
        bid_count=6,
        item_end_date=past,
    )
    repo.upsert_observed_auction(1, "na01-r1-810", ended_listing)
    promoted = repo.finalize_ended_auctions()
    assert promoted == 1
    observed_comps = repo.get_sold_comps("na01-r1-810", sources=["observed"])
    assert len(observed_comps) == 1
    assert observed_comps[0].landed_cost == 85.0
    repo.close()


async def test_scheduler_sweeps_log_alerts_and_record_discord_feedback() -> None:
    repo = DatabaseRepository(":memory:")
    repo.init_db()
    settings = Settings(mock_mode=True, quiet_hours_enabled=False)
    sold_provider = CompositeSoldCompsProvider(
        [
            ManualImportSoldCompsProvider(repo),
            ObserveToEndSoldCompsProvider(repo),
            MockSoldCompsProvider(),
        ]
    )
    service = DealFinderService(
        settings=settings,
        repo=repo,
        browse_provider=MockEbayBrowseClient(),
        sold_provider=sold_provider,
    )

    watch = await service.create_watch("32GB DDR5 6000 CL30 RAM", priority=WatchPriority.HOT)
    assert watch.id is not None

    received: list[AlertEvent] = []

    async def on_alert(event: AlertEvent) -> None:
        received.append(event)

    scheduler = DealScheduler(service=service, on_alert=on_alert)
    bin_count = await scheduler.run_bin_sweep(priority=WatchPriority.HOT)
    auction_count = await scheduler.run_auction_discovery()

    assert bin_count >= 1
    assert auction_count >= 1
    assert len(received) == bin_count + auction_count

    # Every emitted alert must be logged in alert_feedback_log with feature snapshots
    first_alert = received[0]
    assert first_alert.alert_log_id is not None
    records = repo.list_alert_feedback()
    assert len(records) == len(received)
    assert records[0].features is not None

    # Record Discord thumbs-up feedback & bought outcome
    updated_vote = repo.record_alert_feedback(
        first_alert.alert_log_id,
        FeedbackVote.THUMBS_UP,
        note="Great landed price",
    )
    assert updated_vote is not None
    assert updated_vote.feedback == FeedbackVote.THUMBS_UP

    updated_outcome = repo.record_alert_outcome(first_alert.alert_log_id, AlertOutcome.BOUGHT)
    assert updated_outcome is not None
    assert updated_outcome.outcome == AlertOutcome.BOUGHT

    labeled = repo.list_alert_feedback(labeled_only=True)
    assert len(labeled) == 1
    assert labeled[0].id == first_alert.alert_log_id

    # Re-running the same BIN sweep should emit 0 duplicates
    assert await scheduler.run_bin_sweep(priority=WatchPriority.HOT) == 0
    repo.close()
