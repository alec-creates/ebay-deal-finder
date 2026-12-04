"""Async APScheduler engine for tiered BIN polling and ending-soon auction refresh."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from ebay_deal_finder.models import AlertEvent, WatchPriority
from ebay_deal_finder.service import DealFinderService

logger = logging.getLogger(__name__)

AlertCallback = Callable[[AlertEvent], Awaitable[None]]


class DealScheduler:
    """Coordinates periodic BIN sweeps, auction discovery, COMPACT fast-polls, and cache cleanup."""

    def __init__(
        self,
        service: DealFinderService,
        on_alert: AlertCallback,
    ) -> None:
        self._service = service
        self._on_alert = on_alert
        self._scheduler = AsyncIOScheduler(timezone=service.settings.timezone)
        self._started = False

    def start(self) -> None:
        """Register tiered polling jobs and start the async scheduler."""
        if self._started:
            return

        self._scheduler.add_job(
            self.run_bin_sweep,
            "interval",
            minutes=10,
            kwargs={"priority": WatchPriority.HOT},
            id="bin_sweep_hot",
            replace_existing=True,
        )
        self._scheduler.add_job(
            self.run_bin_sweep,
            "interval",
            minutes=30,
            kwargs={"priority": WatchPriority.NORMAL},
            id="bin_sweep_normal",
            replace_existing=True,
        )
        self._scheduler.add_job(
            self.run_bin_sweep,
            "interval",
            minutes=120,
            kwargs={"priority": WatchPriority.RELAXED},
            id="bin_sweep_relaxed",
            replace_existing=True,
        )
        self._scheduler.add_job(
            self.run_auction_discovery,
            "interval",
            minutes=30,
            id="auction_discovery",
            replace_existing=True,
        )
        self._scheduler.add_job(
            self.run_fast_poll_refresh,
            "interval",
            minutes=5,
            id="auction_fast_poll",
            replace_existing=True,
        )
        self._scheduler.add_job(
            self.run_cache_maintenance,
            "interval",
            hours=12,
            id="cache_maintenance",
            replace_existing=True,
        )
        self._scheduler.start()
        self._started = True
        logger.info("DealScheduler started with tiered BIN & auction polling jobs.")

    def shutdown(self) -> None:
        """Stop the scheduler cleanly."""
        if self._started:
            self._scheduler.shutdown(wait=False)
            self._started = False

    async def _dispatch_all(self, events: list[AlertEvent]) -> int:
        sent = 0
        for event in events:
            try:
                await self._on_alert(event)
                sent += 1
            except Exception as exc:
                logger.exception(
                    "Failed to dispatch alert for watch #%s item %s: %s",
                    event.watch_id,
                    event.scored_deal.listing.item_id,
                    exc,
                )
        return sent

    async def run_bin_sweep(
        self,
        *,
        priority: WatchPriority | None = None,
        now: datetime | None = None,
    ) -> int:
        """Run newly-listed BIN sweeps for active watches matching `priority` (or all)."""
        watches = self._service.repo.list_watches(active_only=True)
        total_sent = 0
        for watch in watches:
            if priority is not None and watch.priority != priority:
                continue
            try:
                events = await self._service.poll_watch_bin(watch, now=now)
                total_sent += await self._dispatch_all(events)
            except Exception as exc:
                logger.exception("BIN sweep failed for watch #%s: %s", watch.id, exc)
        return total_sent

    async def run_auction_discovery(self, *, now: datetime | None = None) -> int:
        """Run ending-soon auction discovery across all active watches."""
        watches = self._service.repo.list_watches(active_only=True)
        total_sent = 0
        for watch in watches:
            try:
                events = await self._service.poll_watch_auctions(watch, now=now)
                total_sent += await self._dispatch_all(events)
            except Exception as exc:
                logger.exception("Auction discovery failed for watch #%s: %s", watch.id, exc)
        return total_sent

    async def run_fast_poll_refresh(self, *, now: datetime | None = None) -> int:
        """Refresh tracked ending-soon auctions via COMPACT and finalize ended ones."""
        try:
            events = await self._service.refresh_fast_poll_auctions(now=now)
            return await self._dispatch_all(events)
        except Exception as exc:
            logger.exception("Fast-poll auction refresh failed: %s", exc)
            return 0

    async def run_cache_maintenance(self, *, now: datetime | None = None) -> int:
        """Purge expired comp cache entries to maintain short-TTL API compliance."""
        ref_now = now or datetime.now(UTC)
        removed = self._service.repo.purge_expired_cache(now=ref_now)
        if removed:
            logger.info("Purged %d expired comp stats cache rows.", removed)
        return removed
