"""Application and rules-engine configuration loaded from environment variables and `.env`."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RulesConfig(BaseModel):
    """Configurable thresholds and toggles for the ordered rules pipeline."""

    # Normalization toggles
    enable_part_number_rule: bool = True
    enable_pc_hardware_rule: bool = True
    enable_apparel_rule: bool = True
    enable_auto_parts_rule: bool = True

    # Comparable matching & noise filtering
    min_similarity: float = Field(default=0.35, ge=0.0, le=1.0)
    enable_bundle_lot_filter: bool = True
    enable_spec_mismatch_filter: bool = True

    # Outlier & recency statistics
    mad_z_threshold: float = Field(default=3.5, gt=0.0)
    half_life_pc_hardware_days: float = Field(default=30.0, gt=0.0)
    half_life_apparel_days: float = Field(default=60.0, gt=0.0)
    half_life_general_days: float = Field(default=60.0, gt=0.0)
    half_life_auto_parts_days: float = Field(default=90.0, gt=0.0)

    # Verdict thresholds & risk penalties
    steal_discount_pct: float = Field(default=25.0, ge=1.0, le=95.0)
    good_deal_discount_pct: float = Field(default=15.0, ge=1.0, le=95.0)
    medium_confidence_extra_discount_pct: float = Field(default=5.0, ge=0.0, le=50.0)
    min_seller_feedback_pct: float = Field(default=97.0, ge=0.0, le=100.0)
    min_seller_feedback_score: int = Field(default=10, ge=0)
    penalty_out_of_radius: float = Field(default=25.0, ge=0.0)
    penalty_low_feedback_pct: float = Field(default=12.0, ge=0.0)
    penalty_low_feedback_score: float = Field(default=10.0, ge=0.0)
    penalty_no_returns: float = Field(default=8.0, ge=0.0)
    penalty_damage_cue: float = Field(default=15.0, ge=0.0)


class Settings(BaseSettings):
    """Runtime settings for eBay Deal Finder.

    Runs 100% locally with zero hosted LLM and zero required paid services.
    Location defaults to ZIP 42001 with a 20-mile local-pickup radius and can
    be overridden via environment variables or updated live via Discord commands.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Runtime
    mock_mode: bool = False
    log_level: str = "INFO"
    database_path: Path = Path("./data/ebay_deal_finder.db")

    # Location defaults (Alec's defaults: ZIP 42001, 20 mi radius)
    default_zip_code: str = Field(default="42001", pattern=r"^\d{5}(-\d{4})?$")
    default_radius_miles: int = Field(default=20, ge=1, le=500)
    ebay_marketplace_id: str = "EBAY_US"

    # Discord Bot
    discord_bot_token: str = ""
    discord_alert_channel_id: int | None = None
    discord_guild_id: int | None = None

    # eBay Browse API (Free tier)
    ebay_client_id: str = ""
    ebay_client_secret: str = ""
    ebay_environment: Literal["production", "sandbox"] = "production"
    ebay_daily_call_budget: int = Field(default=4500, ge=1, le=100000)

    # Sold Comps Provider (Swappable; paid 3rd-party is strictly optional)
    sold_comps_provider: Literal["composite", "mock", "manual", "observe", "third_party"] = (
        "composite"
    )
    sold_comps_api_url: str = ""
    sold_comps_api_key: str = ""
    sold_comps_cache_ttl_hours: int = Field(default=24, ge=1, le=720)

    # Rules engine overrides
    rule_steal_discount_pct: float = Field(default=25.0, ge=1.0, le=95.0)
    rule_good_deal_discount_pct: float = Field(default=15.0, ge=1.0, le=95.0)
    rule_min_similarity: float = Field(default=0.35, ge=0.0, le=1.0)
    rule_min_seller_feedback_pct: float = Field(default=97.0, ge=0.0, le=100.0)
    rule_min_seller_feedback_score: int = Field(default=10, ge=0)

    # Quiet hours & dedup controls
    timezone: str = "America/Chicago"
    quiet_hours_enabled: bool = True
    quiet_hours_start: int = Field(default=23, ge=0, le=23)
    quiet_hours_end: int = Field(default=7, ge=0, le=23)
    quiet_hours_bypass_steals: bool = True
    quiet_hours_bypass_urgent_auctions: bool = True
    realert_min_price_drop_pct: float = Field(default=8.0, ge=1.0, le=90.0)

    @property
    def ebay_api_base_url(self) -> str:
        """Return the eBay API root URL for the configured environment."""
        if self.ebay_environment == "sandbox":
            return "https://api.sandbox.ebay.com"
        return "https://api.ebay.com"

    @property
    def has_ebay_credentials(self) -> bool:
        """Whether eBay Browse API credentials are populated."""
        return bool(self.ebay_client_id.strip() and self.ebay_client_secret.strip())

    def build_rules_config(self) -> RulesConfig:
        """Build a `RulesConfig` populated from environment overrides."""
        return RulesConfig(
            min_similarity=self.rule_min_similarity,
            steal_discount_pct=self.rule_steal_discount_pct,
            good_deal_discount_pct=self.rule_good_deal_discount_pct,
            min_seller_feedback_pct=self.rule_min_seller_feedback_pct,
            min_seller_feedback_score=self.rule_min_seller_feedback_score,
        )
