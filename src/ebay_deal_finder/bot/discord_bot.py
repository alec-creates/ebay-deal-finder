"""Discord slash-command bot and alert dispatcher for eBay Deal Finder."""

from __future__ import annotations

import logging
import re

import discord
from discord import app_commands

from ebay_deal_finder.bot.embeds import (
    build_alert_embed,
    build_check_embeds,
    build_watch_list_embed,
)
from ebay_deal_finder.bot.views import AlertActionView
from ebay_deal_finder.models import AlertEvent, AlertOutcome, ConditionTier, WatchPriority
from ebay_deal_finder.scheduler.engine import DealScheduler
from ebay_deal_finder.service import DealFinderService

logger = logging.getLogger(__name__)

_ZIP_RE = re.compile(r"^\d{5}(-\d{4})?$")


class DealFinderBot(discord.Client):
    """Alert-only Discord bot providing slash commands and scheduled deal alerts."""

    def __init__(self, service: DealFinderService) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.service = service
        self.tree = app_commands.CommandTree(self)
        self.scheduler = DealScheduler(service=service, on_alert=self.dispatch_alert)
        self._register_commands()

    async def setup_hook(self) -> None:
        """Sync slash commands and start the tiered polling scheduler."""
        guild_id = self.service.settings.discord_guild_id
        if guild_id is not None:
            guild = discord.Object(id=guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Synced slash commands to guild %s.", guild_id)
        else:
            await self.tree.sync()
            logger.info("Synced global slash commands.")
        self.scheduler.start()

    async def close(self) -> None:
        self.scheduler.shutdown()
        self.service.repo.close()
        await super().close()

    async def on_ready(self) -> None:
        zip_code, radius = self.service.get_location()
        logger.info(
            "Logged in as %s | default location ZIP=%s radius=%d mi | mock=%s",
            self.user,
            zip_code,
            radius,
            self.service.settings.mock_mode,
        )

    async def dispatch_alert(self, event: AlertEvent) -> None:
        """Send an `AlertEvent` embed with interactive buttons to the configured Discord channel."""
        watch = self.service.repo.get_watch(event.watch_id)
        channel_id = (
            watch.channel_id
            if watch and watch.channel_id
            else self.service.settings.discord_alert_channel_id
        )
        if channel_id is None:
            logger.warning(
                "No Discord alert channel configured; skipping alert for watch #%s.", event.watch_id
            )
            return

        channel = self.get_channel(channel_id)
        if channel is None:
            channel = await self.fetch_channel(channel_id)

        if not isinstance(channel, discord.abc.Messageable):
            logger.warning("Channel %s is not messageable.", channel_id)
            return

        embed = build_alert_embed(event)
        view = AlertActionView(
            service=self.service,
            watch_id=event.watch_id,
            item_id=event.scored_deal.listing.item_id,
            item_url=event.scored_deal.listing.item_web_url,
            alert_log_id=event.alert_log_id,
        )
        await channel.send(embed=embed, view=view)

    def _register_commands(self) -> None:
        @self.tree.command(
            name="check",
            description="Check current eBay deals, sold comp percentiles, and external links.",
        )
        @app_commands.describe(
            query="Item, part number, spec, or search idea (e.g. '32GB DDR5 6000 CL30 RAM')",
            condition="Optional condition filter",
            zip_code="Optional override ZIP code (defaults to saved location)",
            radius="Optional override local-pickup radius in miles",
            max_price="Optional manual max landed price target (USD)",
        )
        @app_commands.choices(
            condition=[
                app_commands.Choice(name="New", value="new"),
                app_commands.Choice(name="Open-Box / Refurb", value="open_box_refurb"),
                app_commands.Choice(name="Used", value="used"),
                app_commands.Choice(name="For Parts", value="for_parts"),
            ]
        )
        async def check_cmd(
            interaction: discord.Interaction,
            query: str,
            condition: app_commands.Choice[str] | None = None,
            zip_code: str | None = None,
            radius: int | None = None,
            max_price: float | None = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            allowed = [ConditionTier(condition.value)] if condition is not None else None
            report = await self.service.check_query(
                query,
                zip_code=zip_code,
                radius_miles=radius,
                allowed_conditions=allowed,
                manual_max_landed=max_price,
            )
            embeds = build_check_embeds(report)
            await interaction.followup.send(embeds=embeds)

        @self.tree.command(
            name="watch",
            description="Follow an item or idea for newly listed BIN deals & ending-soon auctions.",
        )
        @app_commands.describe(
            query="Search query to watch",
            priority="Polling frequency tier",
            max_price="Optional manual max landed price override (USD)",
            radius="Optional local-pickup radius override in miles",
            exclude="Comma-separated negative keywords to exclude",
        )
        @app_commands.choices(
            priority=[
                app_commands.Choice(name="Hot (every 10m)", value="hot"),
                app_commands.Choice(name="Normal (every 30m)", value="normal"),
                app_commands.Choice(name="Relaxed (every 2h)", value="relaxed"),
            ]
        )
        async def watch_cmd(
            interaction: discord.Interaction,
            query: str,
            priority: app_commands.Choice[str] | None = None,
            max_price: float | None = None,
            radius: int | None = None,
            exclude: str | None = None,
        ) -> None:
            prio = WatchPriority(priority.value) if priority is not None else WatchPriority.NORMAL
            extra_excludes = [w.strip() for w in (exclude or "").split(",") if w.strip()]
            watch = await self.service.create_watch(
                query,
                priority=prio,
                manual_max_landed=max_price,
                radius_miles=radius,
                extra_excludes=extra_excludes,
                channel_id=interaction.channel_id,
            )
            target_str = (
                f"<= ${watch.manual_max_landed:.2f} landed (manual)"
                if watch.manual_max_landed is not None
                else "auto (<= p25 of sold comps)"
            )
            excl_str = (
                ", ".join(f"-{kw}" for kw in watch.exclude_keywords)
                if watch.exclude_keywords
                else "none"
            )
            await interaction.response.send_message(
                f"Created Watch **#{watch.id}** for `{watch.raw_query}`\n"
                f"- Category: `{watch.spec.category.value}` | Priority: `{watch.priority.value}`\n"
                f"- Target: {target_str}\n"
                f"- Location: ZIP `{watch.zip_code}` ({watch.radius_miles} mi radius)\n"
                f"- Exclude keywords: `{excl_str}`"
            )

        @self.tree.command(name="list", description="List all active eBay watches.")
        async def list_cmd(interaction: discord.Interaction) -> None:
            watches = self.service.repo.list_watches(active_only=True)
            zip_code, radius = self.service.get_location()
            embed = build_watch_list_embed(watches, zip_code, radius)
            await interaction.response.send_message(embed=embed)

        @self.tree.command(name="unwatch", description="Stop watching an item by Watch ID.")
        @app_commands.describe(watch_id="Watch ID from /list")
        async def unwatch_cmd(interaction: discord.Interaction, watch_id: int) -> None:
            removed = self.service.repo.deactivate_watch(watch_id)
            if not removed:
                await interaction.response.send_message(
                    f"Watch #{watch_id} not found.", ephemeral=True
                )
                return
            await interaction.response.send_message(f"Deactivated Watch **#{watch_id}**.")

        @self.tree.command(
            name="tune",
            description="Adjust priority, target max price, excludes, or location on a watch.",
        )
        @app_commands.describe(
            watch_id="Watch ID from /list",
            priority="Updated polling tier",
            max_price="Set manual max landed price (USD)",
            clear_max="Revert to automatic <= p25 percentile pricing",
            add_exclude="Comma-separated exclude keywords to add",
            remove_exclude="Comma-separated exclude keywords to remove",
            zip_code="Override ZIP code for this watch",
            radius="Override local-pickup radius in miles for this watch",
        )
        @app_commands.choices(
            priority=[
                app_commands.Choice(name="Hot (10m)", value="hot"),
                app_commands.Choice(name="Normal (30m)", value="normal"),
                app_commands.Choice(name="Relaxed (2h)", value="relaxed"),
            ]
        )
        async def tune_cmd(
            interaction: discord.Interaction,
            watch_id: int,
            priority: app_commands.Choice[str] | None = None,
            max_price: float | None = None,
            clear_max: bool = False,
            add_exclude: str | None = None,
            remove_exclude: str | None = None,
            zip_code: str | None = None,
            radius: int | None = None,
        ) -> None:
            if zip_code is not None and not _ZIP_RE.match(zip_code.strip()):
                await interaction.response.send_message(
                    "Invalid US ZIP code format (expected 5 digits, e.g. `42001`).", ephemeral=True
                )
                return
            updated = self.service.repo.update_watch(
                watch_id,
                priority=WatchPriority(priority.value) if priority else None,
                manual_max_landed=max_price,
                clear_manual_max=clear_max,
                add_excludes=[w.strip() for w in (add_exclude or "").split(",") if w.strip()],
                remove_excludes=[w.strip() for w in (remove_exclude or "").split(",") if w.strip()],
                zip_code=zip_code.strip() if zip_code else None,
                radius_miles=radius,
            )
            if updated is None:
                await interaction.response.send_message(
                    f"Watch #{watch_id} not found.", ephemeral=True
                )
                return
            await interaction.response.send_message(
                f"Updated Watch **#{updated.id}** (`{updated.raw_query}`): "
                f"priority=`{updated.priority.value}`, "
                f"max=`{updated.manual_max_landed or 'auto p25'}`, "
                f"location=`{updated.zip_code}` ({updated.radius_miles} mi), "
                f"excludes=`{', '.join(updated.exclude_keywords) or 'none'}`."
            )

        @self.tree.command(
            name="location",
            description="View or update default ZIP code (default 42001) and pickup radius (default 20 mi).",
        )
        @app_commands.describe(
            zip_code="New 5-digit US ZIP code (e.g. 42001)",
            radius="New default local-pickup radius in miles (1-500)",
        )
        async def location_cmd(
            interaction: discord.Interaction,
            zip_code: str | None = None,
            radius: int | None = None,
        ) -> None:
            current_zip, current_radius = self.service.get_location()
            if zip_code is None and radius is None:
                await interaction.response.send_message(
                    f"Current default location: ZIP `{current_zip}` with a **{current_radius} mile** pickup radius."
                )
                return

            new_zip = zip_code.strip() if zip_code else current_zip
            new_radius = radius if radius is not None else current_radius
            if not _ZIP_RE.match(new_zip):
                await interaction.response.send_message(
                    "Invalid US ZIP code format (expected 5 digits, e.g. `42001`).", ephemeral=True
                )
                return
            if not (1 <= new_radius <= 500):
                await interaction.response.send_message(
                    "Radius must be between 1 and 500 miles.", ephemeral=True
                )
                return

            self.service.update_location(new_zip, new_radius)
            await interaction.response.send_message(
                f"Updated default location to ZIP `{new_zip}` with a **{new_radius} mile** pickup radius."
            )

        @self.tree.command(
            name="import_comps",
            description="Manually seed sold comp prices (e.g. from Terapeak or 130point) for a query.",
        )
        @app_commands.describe(
            query="Item query these sold comps belong to",
            prices="Comma-separated landed sold prices in USD (e.g. '1650, 1750, 1800, 1725, 1850')",
            condition="Condition bucket for these comps",
        )
        @app_commands.choices(
            condition=[
                app_commands.Choice(name="New", value="new"),
                app_commands.Choice(name="Open-Box / Refurb", value="open_box_refurb"),
                app_commands.Choice(name="Used", value="used"),
                app_commands.Choice(name="For Parts", value="for_parts"),
            ]
        )
        async def import_comps_cmd(
            interaction: discord.Interaction,
            query: str,
            prices: str,
            condition: app_commands.Choice[str] | None = None,
        ) -> None:
            try:
                parsed_prices = [
                    float(p.replace("$", "").strip()) for p in prices.split(",") if p.strip()
                ]
                if not parsed_prices:
                    raise ValueError
            except ValueError:
                await interaction.response.send_message(
                    "Provide comma-separated numbers, e.g. `1650, 1750, 1800`.", ephemeral=True
                )
                return

            spec = self.service.normalizer.normalize(query)
            tier = ConditionTier(condition.value) if condition else ConditionTier.USED
            count = self.service.manual_importer.import_price_list(
                spec.query_key, parsed_prices, condition_tier=tier
            )
            await interaction.response.send_message(
                f"Imported **{count}** manual sold comps for `{spec.normalized_query}` (`{tier.value}`)."
            )

        @self.tree.command(
            name="outcome",
            description="Record the outcome of a logged alert for future ranker training data.",
        )
        @app_commands.describe(
            alert_id="Alert # shown in the alert footer",
            outcome="Outcome for this deal alert",
            note="Optional short note explaining why",
        )
        @app_commands.choices(
            outcome=[
                app_commands.Choice(name="Bought", value="bought"),
                app_commands.Choice(name="Passed", value="passed"),
                app_commands.Choice(name="Missed / Sold Out", value="missed"),
                app_commands.Choice(name="Bad Match", value="bad_match"),
            ]
        )
        async def outcome_cmd(
            interaction: discord.Interaction,
            alert_id: int,
            outcome: app_commands.Choice[str],
            note: str | None = None,
        ) -> None:
            record = self.service.repo.record_alert_outcome(
                alert_id,
                AlertOutcome(outcome.value),
                note=note,
            )
            if record is None:
                await interaction.response.send_message(
                    f"Alert #{alert_id} not found.", ephemeral=True
                )
                return
            await interaction.response.send_message(
                f"Recorded outcome `{record.outcome}` for Alert **#{record.id}** (`{record.title[:60]}`)."
            )
