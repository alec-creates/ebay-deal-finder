"""Ordered, configurable alert-trigger rule pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ebay_deal_finder.models import AuctionStage, DealVerdict, ScoredDeal


@dataclass
class AlertTriggerContext:
    """Input evaluated by the ordered alert-trigger pipeline."""

    scored_deal: ScoredDeal
    alert_type: str  # "bin_deal" | "auction_ending" | "auction_urgent"
    is_quiet_hours: bool = False
    bypass_quiet_for_steals: bool = True
    bypass_quiet_for_urgent_auctions: bool = True


@dataclass
class AlertTriggerDecision:
    """Result of running an ordered `AlertTriggerPipeline`."""

    should_trigger: bool
    alert_type: str
    passed_rules: list[str] = field(default_factory=list)
    blocked_by: str | None = None
    reason: str = ""


class AlertTriggerRule(Protocol):
    """Protocol for an ordered rule deciding whether a scored deal triggers an alert."""

    name: str
    order: int
    enabled: bool

    def evaluate(self, ctx: AlertTriggerContext) -> tuple[bool, str]:
        """Return `(passed, reason)`."""
        ...


class BinVerdictTriggerRule:
    """Requires Buy It Now deals to reach GOOD_DEAL or STEAL verdict."""

    name = "bin_verdict_threshold"
    order = 10

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def evaluate(self, ctx: AlertTriggerContext) -> tuple[bool, str]:
        if ctx.alert_type != "bin_deal":
            return True, "not a BIN alert"
        if ctx.scored_deal.verdict in {DealVerdict.STEAL, DealVerdict.GOOD_DEAL}:
            return True, f"verdict={ctx.scored_deal.verdict.value}"
        return False, f"verdict {ctx.scored_deal.verdict.value} below alert threshold"


class AuctionStageTriggerRule:
    """Requires ending auctions to reach ACTIONABLE_ALERT or URGENT_ALERT."""

    name = "auction_stage_threshold"
    order = 15

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def evaluate(self, ctx: AlertTriggerContext) -> tuple[bool, str]:
        if ctx.alert_type == "bin_deal":
            return True, "not an auction alert"
        ae = ctx.scored_deal.auction_eval
        if ae is None or not ae.should_alert:
            return False, "auction stage not actionable"
        if ae.stage in {AuctionStage.ACTIONABLE_ALERT, AuctionStage.URGENT_ALERT}:
            return True, f"auction_stage={ae.stage.value}"
        return False, f"auction_stage={ae.stage.value}"


class LocalPickupTriggerRule:
    """Suppresses local-pickup-only listings that exceed the watch's drive radius."""

    name = "local_pickup_radius"
    order = 20

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def evaluate(self, ctx: AlertTriggerContext) -> tuple[bool, str]:
        if ctx.scored_deal.is_local_pickup_within_radius is False:
            return False, "local pickup outside configured radius"
        return True, "within radius or shippable"


class QuietHoursTriggerRule:
    """Suppresses routine alerts during quiet hours unless Steal/Urgent bypass applies."""

    name = "quiet_hours_guard"
    order = 30

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def evaluate(self, ctx: AlertTriggerContext) -> tuple[bool, str]:
        if not ctx.is_quiet_hours:
            return True, "outside quiet hours"
        if ctx.scored_deal.verdict == DealVerdict.STEAL and ctx.bypass_quiet_for_steals:
            return True, "steal bypassed quiet hours"
        if ctx.alert_type == "auction_urgent" and ctx.bypass_quiet_for_urgent_auctions:
            return True, "urgent auction bypassed quiet hours"
        return False, "suppressed during quiet hours"


class AlertTriggerPipeline:
    """Executes enabled `AlertTriggerRule`s in ascending `order`."""

    def __init__(self, rules: list[AlertTriggerRule] | None = None) -> None:
        default_rules: list[AlertTriggerRule] = [
            BinVerdictTriggerRule(),
            AuctionStageTriggerRule(),
            LocalPickupTriggerRule(),
            QuietHoursTriggerRule(),
        ]
        self._rules = sorted(rules if rules is not None else default_rules, key=lambda r: r.order)

    @property
    def rules(self) -> list[AlertTriggerRule]:
        return list(self._rules)

    def evaluate(self, ctx: AlertTriggerContext) -> AlertTriggerDecision:
        passed: list[str] = []
        for rule in self._rules:
            if not rule.enabled:
                continue
            ok, reason = rule.evaluate(ctx)
            if not ok:
                return AlertTriggerDecision(
                    should_trigger=False,
                    alert_type=ctx.alert_type,
                    passed_rules=passed,
                    blocked_by=rule.name,
                    reason=reason,
                )
            passed.append(rule.name)
        return AlertTriggerDecision(
            should_trigger=True,
            alert_type=ctx.alert_type,
            passed_rules=passed,
            reason="all trigger rules passed",
        )
