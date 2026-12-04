"""Discord bot interface: slash commands, rich embeds, and interactive alert buttons."""

from ebay_deal_finder.bot.discord_bot import DealFinderBot
from ebay_deal_finder.bot.embeds import (
    build_alert_embed,
    build_check_embeds,
    build_watch_list_embed,
)
from ebay_deal_finder.bot.views import AlertActionView

__all__ = [
    "AlertActionView",
    "DealFinderBot",
    "build_alert_embed",
    "build_check_embeds",
    "build_watch_list_embed",
]
