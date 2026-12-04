"""Interactive Discord UI views and modals for alert feedback and watch tuning."""

from __future__ import annotations

import discord

from ebay_deal_finder.models import FeedbackVote
from ebay_deal_finder.service import DealFinderService


class ExcludeKeywordModal(discord.ui.Modal, title="Add Exclude Keyword"):
    """Modal allowing one-tap negative keyword addition from a noisy alert."""

    keyword: discord.ui.TextInput[discord.ui.Modal] = discord.ui.TextInput(
        label="Keyword to exclude from future alerts",
        placeholder="e.g. bracket, cover, broken, box",
        max_length=64,
    )

    def __init__(self, service: DealFinderService, watch_id: int) -> None:
        super().__init__()
        self._service = service
        self._watch_id = watch_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        word = str(self.keyword.value).strip().lower()
        if not word:
            await interaction.response.send_message("Please provide a keyword.", ephemeral=True)
            return
        updated = self._service.repo.update_watch(self._watch_id, add_excludes=[word])
        if updated is None:
            await interaction.response.send_message(
                f"Watch #{self._watch_id} was not found.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Added `-{word}` to Watch #{self._watch_id} (`{updated.raw_query}`).",
            ephemeral=True,
        )


class MaxPriceModal(discord.ui.Modal, title="Set Manual Max Landed Price"):
    """Modal allowing quick target-price override on a watch."""

    max_price: discord.ui.TextInput[discord.ui.Modal] = discord.ui.TextInput(
        label="Max landed price (USD, including shipping)",
        placeholder="e.g. 150.00",
        max_length=16,
    )

    def __init__(self, service: DealFinderService, watch_id: int) -> None:
        super().__init__()
        self._service = service
        self._watch_id = watch_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            value = float(str(self.max_price.value).replace("$", "").strip())
            if value <= 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message(
                "Enter a positive numeric USD price.", ephemeral=True
            )
            return

        updated = self._service.repo.update_watch(self._watch_id, manual_max_landed=value)
        if updated is None:
            await interaction.response.send_message(
                f"Watch #{self._watch_id} was not found.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"Watch #{self._watch_id} target set to <= **${value:.2f}** landed.",
            ephemeral=True,
        )


class AlertActionView(discord.ui.View):
    """Interactive buttons attached to deal alerts (feedback logging + quick watch tuning)."""

    def __init__(
        self,
        service: DealFinderService,
        watch_id: int,
        item_id: str,
        item_url: str,
        alert_log_id: int | None = None,
    ) -> None:
        super().__init__(timeout=None)
        self._service = service
        self._watch_id = watch_id
        self._item_id = item_id
        self._alert_log_id = alert_log_id

        if item_url:
            self.add_item(
                discord.ui.Button(
                    label="View on eBay",
                    style=discord.ButtonStyle.link,
                    url=item_url,
                )
            )

    @discord.ui.button(label="Thumbs Up", style=discord.ButtonStyle.success, row=0)
    async def thumbs_up_btn(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button[AlertActionView],
    ) -> None:
        if self._alert_log_id is None:
            await interaction.response.send_message(
                "Alert feedback logging ID unavailable.", ephemeral=True
            )
            return
        self._service.repo.record_alert_feedback(self._alert_log_id, FeedbackVote.THUMBS_UP)
        await interaction.response.send_message(
            f"Logged **thumbs up** feedback for Alert #{self._alert_log_id}.",
            ephemeral=True,
        )

    @discord.ui.button(label="Thumbs Down", style=discord.ButtonStyle.danger, row=0)
    async def thumbs_down_btn(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button[AlertActionView],
    ) -> None:
        if self._alert_log_id is None:
            await interaction.response.send_message(
                "Alert feedback logging ID unavailable.", ephemeral=True
            )
            return
        self._service.repo.record_alert_feedback(self._alert_log_id, FeedbackVote.THUMBS_DOWN)
        await interaction.response.send_message(
            f"Logged **thumbs down** feedback for Alert #{self._alert_log_id}.",
            ephemeral=True,
        )

    @discord.ui.button(label="Exclude Word", style=discord.ButtonStyle.secondary, row=1)
    async def exclude_word_btn(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button[AlertActionView],
    ) -> None:
        await interaction.response.send_modal(ExcludeKeywordModal(self._service, self._watch_id))

    @discord.ui.button(label="Snooze 24h", style=discord.ButtonStyle.secondary, row=1)
    async def snooze_btn(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button[AlertActionView],
    ) -> None:
        self._service.repo.snooze_item(self._watch_id, self._item_id, hours=24)
        await interaction.response.send_message(
            f"Snoozed listing `{self._item_id}` on Watch #{self._watch_id} for 24 hours.",
            ephemeral=True,
        )

    @discord.ui.button(label="Edit Max Price", style=discord.ButtonStyle.primary, row=1)
    async def edit_max_btn(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button[AlertActionView],
    ) -> None:
        await interaction.response.send_modal(MaxPriceModal(self._service, self._watch_id))
