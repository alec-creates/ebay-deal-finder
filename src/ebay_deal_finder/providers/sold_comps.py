"""Swappable SoldCompsProvider interface and concrete implementations.

Because eBay decommissioned the Finding API (Feb 2025), restricts Marketplace
Insights, and placed public web Sold filters behind a login wall (July 2026),
all sold-history sources sit behind `SoldCompsProvider` so Alec can freely swap
between manual Terapeak/CSV imports, first-party observe-to-end records, a
free-tier third-party API, or recorded mock fixtures.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from ebay_deal_finder.engine.filtering import normalize_condition_tier
from ebay_deal_finder.models import ConditionTier, SearchSpec, SoldComp
from ebay_deal_finder.providers.ebay_browse import load_fixture_payload, match_fixture_key
from ebay_deal_finder.storage.repository import DatabaseRepository

logger = logging.getLogger(__name__)


class SoldCompsProvider(Protocol):
    """Protocol for any historical sold-comparable data source."""

    @property
    def name(self) -> str: ...

    async def get_sold_comps(
        self,
        spec: SearchSpec,
        *,
        limit: int = 50,
    ) -> list[SoldComp]: ...


class MockSoldCompsProvider:
    """Fixture-backed sold-comps provider for offline demos and deterministic tests."""

    def __init__(self, fixture_data: dict[str, Any] | None = None) -> None:
        self._data = fixture_data if fixture_data is not None else load_fixture_payload()

    @property
    def name(self) -> str:
        return "mock_fixtures"

    async def get_sold_comps(
        self,
        spec: SearchSpec,
        *,
        limit: int = 50,
    ) -> list[SoldComp]:
        queries_map: dict[str, Any] = self._data.get("queries", {})
        matched_key = match_fixture_key(spec.normalized_query, list(queries_map.keys()))
        if matched_key is None:
            return []

        now = datetime.now(UTC)
        raw_comps: list[dict[str, Any]] = queries_map[matched_key].get("sold_comps", [])
        results: list[SoldComp] = []
        for raw in raw_comps[:limit]:
            age_days = float(raw.get("age_days", 14))
            results.append(
                SoldComp(
                    title=str(raw["title"]),
                    price=float(raw["price"]),
                    shipping_cost=float(raw.get("shipping_cost", 0.0)),
                    condition_tier=ConditionTier(str(raw.get("condition_tier", "used"))),
                    sold_date=now - timedelta(days=age_days),
                    source="mock",
                    local_pickup_only=bool(raw.get("local_pickup_only", False)),
                    item_url=raw.get("item_url"),
                )
            )
        return results


class ManualImportSoldCompsProvider:
    """Reads & imports manually seeded comps (e.g. Terapeak / 130point CSV or JSON)."""

    def __init__(self, repo: DatabaseRepository) -> None:
        self._repo = repo

    @property
    def name(self) -> str:
        return "manual_import"

    async def get_sold_comps(
        self,
        spec: SearchSpec,
        *,
        limit: int = 50,
    ) -> list[SoldComp]:
        return self._repo.get_sold_comps(spec.query_key, sources=["manual"], limit=limit)

    def import_from_csv(self, query_key: str, csv_text: str) -> int:
        """Import sold comps from CSV (`title,price,shipping,condition,sold_date`)."""
        reader = csv.DictReader(io.StringIO(csv_text.strip()))
        comps: list[SoldComp] = []
        now = datetime.now(UTC)
        for row in reader:
            raw_price = (row.get("price") or "").replace("$", "").replace(",", "").strip()
            if not raw_price:
                continue
            price = float(raw_price)
            raw_ship = (
                (row.get("shipping") or row.get("shipping_cost") or "0")
                .replace("$", "")
                .replace(",", "")
                .strip()
            )
            shipping = float(raw_ship) if raw_ship else 0.0
            title = (row.get("title") or query_key).strip()
            cond_raw = (row.get("condition") or row.get("condition_tier") or "used").strip()
            tier = normalize_condition_tier(condition_raw=cond_raw, title=title)
            sold_date = now
            if raw_date := (row.get("sold_date") or "").strip():
                try:
                    parsed_dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    sold_date = parsed_dt if parsed_dt.tzinfo else parsed_dt.replace(tzinfo=UTC)
                except ValueError:
                    sold_date = now
            comps.append(
                SoldComp(
                    title=title,
                    price=price,
                    shipping_cost=shipping,
                    condition_tier=tier,
                    sold_date=sold_date,
                    source="manual",
                )
            )
        return self._repo.save_sold_comps(query_key, comps)

    def import_from_json(self, query_key: str, json_text: str) -> int:
        """Import sold comps from a JSON array of comp objects."""
        payload = json.loads(json_text)
        if not isinstance(payload, list):
            raise ValueError("Expected a JSON list of comp objects.")
        comps: list[SoldComp] = []
        now = datetime.now(UTC)
        for item in payload:
            if not isinstance(item, dict) or "price" not in item:
                continue
            title = str(item.get("title") or query_key)
            tier = normalize_condition_tier(
                condition_raw=str(item.get("condition") or item.get("condition_tier") or "used"),
                title=title,
            )
            sold_date = now
            if item.get("sold_date"):
                parsed = datetime.fromisoformat(str(item["sold_date"]).replace("Z", "+00:00"))
                sold_date = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
            shipping_val = item.get("shipping_cost")
            if shipping_val is None:
                shipping_val = item.get("shipping", 0.0)
            comps.append(
                SoldComp(
                    title=title,
                    price=float(item["price"]),
                    shipping_cost=float(shipping_val or 0.0),
                    condition_tier=tier,
                    sold_date=sold_date,
                    source="manual",
                    local_pickup_only=bool(item.get("local_pickup_only", False)),
                )
            )
        return self._repo.save_sold_comps(query_key, comps)

    def import_price_list(
        self,
        query_key: str,
        prices: list[float],
        condition_tier: ConditionTier = ConditionTier.USED,
    ) -> int:
        """Quickly seed manual sold comps from a list of landed sale prices (e.g. from Discord)."""
        now = datetime.now(UTC)
        comps = [
            SoldComp(
                title=f"{query_key} (manual comp #{idx + 1})",
                price=round(price, 2),
                shipping_cost=0.0,
                condition_tier=condition_tier,
                sold_date=now - timedelta(days=idx * 2),
                source="manual",
            )
            for idx, price in enumerate(prices)
            if price > 0
        ]
        return self._repo.save_sold_comps(query_key, comps)


class ObserveToEndSoldCompsProvider:
    """First-party compliant sold-comps provider backed by observed Browse auction closes."""

    def __init__(self, repo: DatabaseRepository) -> None:
        self._repo = repo

    @property
    def name(self) -> str:
        return "observe_to_end"

    async def get_sold_comps(
        self,
        spec: SearchSpec,
        *,
        limit: int = 50,
    ) -> list[SoldComp]:
        return self._repo.get_sold_comps(spec.query_key, sources=["observed"], limit=limit)


class ThirdPartyHttpSoldCompsProvider:
    """Swappable HTTP adapter for free-tier third-party sold-data APIs (CompsAPI / SoldComps.io).

    Gracefully returns an empty list when unconfigured or if the upstream service
    experiences an outage or anti-bot disruption.
    """

    def __init__(
        self,
        api_url: str,
        api_key: str,
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._api_url = api_url.strip()
        self._api_key = api_key.strip()
        self._external_client = http_client
        self._timeout = timeout_seconds

    @property
    def name(self) -> str:
        return "third_party_http"

    @property
    def configured(self) -> bool:
        return bool(self._api_url and self._api_key)

    async def get_sold_comps(
        self,
        spec: SearchSpec,
        *,
        limit: int = 50,
    ) -> list[SoldComp]:
        if not self.configured:
            return []

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "X-API-Key": self._api_key,
            "Accept": "application/json",
        }
        params = {"q": spec.normalized_query, "limit": str(limit)}

        async def _fetch(client: httpx.AsyncClient) -> list[SoldComp]:
            resp = await client.get(self._api_url, headers=headers, params=params)
            resp.raise_for_status()
            payload = resp.json()
            items = (
                payload
                if isinstance(payload, list)
                else payload.get("items") or payload.get("results") or payload.get("sales") or []
            )
            comps: list[SoldComp] = []
            now = datetime.now(UTC)
            for item in items[:limit]:
                if not isinstance(item, dict):
                    continue
                price = float(item.get("price") or item.get("sold_price") or 0.0)
                if price <= 0:
                    continue
                title = str(item.get("title") or spec.normalized_query)
                shipping = float(item.get("shipping") or item.get("shipping_cost") or 0.0)
                sold_dt = now
                raw_date = item.get("sold_date") or item.get("date")
                if raw_date:
                    try:
                        parsed = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
                        sold_dt = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
                    except ValueError:
                        sold_dt = now
                comps.append(
                    SoldComp(
                        title=title,
                        price=price,
                        shipping_cost=shipping,
                        condition_tier=normalize_condition_tier(
                            condition_raw=str(item.get("condition") or "used"),
                            title=title,
                        ),
                        sold_date=sold_dt,
                        source="third_party",
                        item_url=item.get("url") or item.get("item_url"),
                    )
                )
            return comps

        try:
            if self._external_client is not None:
                return await _fetch(self._external_client)
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                return await _fetch(client)
        except Exception as exc:
            logger.warning("Third-party sold comps provider failed (%s): %s", self._api_url, exc)
            return []


class CompositeSoldCompsProvider:
    """Aggregates multiple `SoldCompsProvider` sources in priority order."""

    def __init__(self, providers: list[SoldCompsProvider]) -> None:
        self._providers = providers

    @property
    def name(self) -> str:
        return "composite(" + ",".join(p.name for p in self._providers) + ")"

    async def get_sold_comps(
        self,
        spec: SearchSpec,
        *,
        limit: int = 80,
    ) -> list[SoldComp]:
        combined: list[SoldComp] = []
        seen_keys: set[tuple[str, float, str]] = set()
        for provider in self._providers:
            batch = await provider.get_sold_comps(spec, limit=limit)
            for comp in batch:
                dedup_key = (
                    comp.title.lower()[:80],
                    comp.landed_cost,
                    comp.sold_date.strftime("%Y-%m-%d"),
                )
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                combined.append(comp)
                if len(combined) >= limit:
                    return combined
        return combined
