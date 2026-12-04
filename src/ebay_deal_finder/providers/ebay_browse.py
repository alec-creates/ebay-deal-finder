"""Official eBay Browse API client (read-only) and fixture-backed mock provider."""

from __future__ import annotations

import base64
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from importlib import resources
from typing import Any, Literal, Protocol

import httpx

from ebay_deal_finder.config import Settings
from ebay_deal_finder.engine.filtering import normalize_condition_tier
from ebay_deal_finder.models import BuyingOption, ConditionTier, Listing, SearchSpec, SellerInfo
from ebay_deal_finder.storage.repository import DatabaseRepository

logger = logging.getLogger(__name__)

BuyingFilter = Literal["ALL", "FIXED_PRICE", "AUCTION"]


class EbayBrowseProvider(Protocol):
    """Read-only interface for querying live eBay listings and ending auctions."""

    @property
    def name(self) -> str: ...

    async def search_items(
        self,
        spec: SearchSpec,
        *,
        zip_code: str = "42001",
        buying_filter: BuyingFilter = "ALL",
        sort: str | None = None,
        limit: int = 50,
        since_watermark: datetime | None = None,
    ) -> list[Listing]: ...

    async def get_item_compact(
        self,
        item_id: str,
        *,
        zip_code: str = "42001",
    ) -> Listing | None: ...


class ApiBudgetExceededError(RuntimeError):
    """Raised when the configured daily eBay Browse API call budget is exhausted."""


def _parse_ebay_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_buying_options(raw_options: list[str] | None) -> list[BuyingOption]:
    parsed: list[BuyingOption] = []
    for opt in raw_options or []:
        try:
            parsed.append(BuyingOption(opt))
        except ValueError:
            continue
    return parsed or [BuyingOption.FIXED_PRICE]


def _extract_shipping(item: dict[str, Any]) -> tuple[float, bool]:
    shipping_options = item.get("shippingOptions") or []
    pickup_options = item.get("pickupOptions") or []

    if not shipping_options and pickup_options:
        return 0.0, True

    costs: list[float] = []
    for opt in shipping_options:
        if opt.get("shippingCostType") == "LOCAL_PICKUP":
            continue
        cost_obj = opt.get("shippingCost")
        if isinstance(cost_obj, dict) and cost_obj.get("value") is not None:
            try:
                costs.append(float(cost_obj["value"]))
            except (TypeError, ValueError):
                continue
    if costs:
        return round(min(costs), 2), False

    if pickup_options:
        return 0.0, True
    return 0.0, False


def parse_browse_item_summary(item: dict[str, Any]) -> Listing:
    """Convert an eBay Browse API itemSummary or COMPACT item JSON object to `Listing`."""
    title = str(item.get("title") or "")
    price_obj = item.get("price") or {}
    bid_obj = item.get("currentBidPrice") or {}
    min_bid_obj = item.get("minimumPriceToBid") or {}

    price = float(price_obj.get("value", 0.0) or 0.0)
    current_bid = float(bid_obj["value"]) if bid_obj.get("value") is not None else None
    if price == 0.0 and current_bid is not None:
        price = current_bid

    shipping_cost, local_pickup_only = _extract_shipping(item)
    condition_raw = str(item.get("condition") or "Used")
    condition_id = str(item.get("conditionId")) if item.get("conditionId") is not None else None
    condition_tier = normalize_condition_tier(
        condition_raw=condition_raw,
        condition_id=condition_id,
        title=title,
    )

    seller_raw = item.get("seller") or {}
    seller = SellerInfo(
        username=str(seller_raw.get("username") or "unknown"),
        feedback_percentage=float(seller_raw.get("feedbackPercentage") or 100.0),
        feedback_score=int(seller_raw.get("feedbackScore") or 0),
    )

    item_location = item.get("itemLocation") or {}
    distance_raw = item.get("distanceFromPickupLocation") or {}
    distance_miles: float | None = None
    if distance_raw.get("value") is not None:
        try:
            distance_miles = float(distance_raw["value"])
        except (TypeError, ValueError):
            distance_miles = None

    return_terms = item.get("returnTerms") or {}
    returns_accepted = bool(return_terms.get("returnsAccepted", True))

    image_obj = item.get("image") or {}
    return Listing(
        item_id=str(item.get("itemId") or ""),
        title=title,
        price=price,
        shipping_cost=shipping_cost,
        currency=str(price_obj.get("currency") or bid_obj.get("currency") or "USD"),
        condition_id=condition_id,
        condition_raw=condition_raw,
        condition_tier=condition_tier,
        buying_options=_parse_buying_options(item.get("buyingOptions")),
        current_bid=current_bid,
        bid_count=int(item.get("bidCount") or 0),
        unique_bidder_count=(
            int(item["uniqueBidderCount"]) if item.get("uniqueBidderCount") is not None else None
        ),
        minimum_price_to_bid=(
            float(min_bid_obj["value"]) if min_bid_obj.get("value") is not None else None
        ),
        reserve_price_met=item.get("reservePriceMet"),
        item_end_date=_parse_ebay_datetime(item.get("itemEndDate")),
        item_creation_date=_parse_ebay_datetime(item.get("itemCreationDate")),
        local_pickup_only=local_pickup_only,
        item_location_zip=item_location.get("postalCode"),
        distance_miles=distance_miles,
        returns_accepted=returns_accepted,
        seller=seller,
        item_web_url=str(item.get("itemWebUrl") or ""),
        image_url=image_obj.get("imageUrl"),
        category_id=(
            str((item.get("categories") or [{}])[0].get("categoryId"))
            if item.get("categories")
            else None
        ),
    )


class EbayBrowseClient:
    """Async read-only client for eBay's official Buy Browse API v1.

    Uses Client Credentials OAuth2, passes `buyingOptions:{AUCTION|FIXED_PRICE}`
    by default so auctions are never silently omitted, and attaches buyer ZIP
    via `X-EBAY-C-ENDUSERCTX`.
    """

    def __init__(
        self,
        settings: Settings,
        repo: DatabaseRepository | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._repo = repo
        self._external_client = http_client
        self._access_token: str | None = None
        self._token_expires_at: datetime | None = None

    @property
    def name(self) -> str:
        return "ebay_browse_api"

    def _check_and_record_budget(self, endpoint_group: str = "browse") -> None:
        if self._repo is None:
            return
        used = self._repo.get_daily_api_usage(endpoint_group)
        if used >= self._settings.ebay_daily_call_budget:
            raise ApiBudgetExceededError(
                f"Daily eBay Browse API budget reached ({used}/{self._settings.ebay_daily_call_budget})."
            )
        self._repo.increment_api_usage(endpoint_group, 1)

    async def _get_access_token(self, client: httpx.AsyncClient) -> str:
        now = datetime.now(UTC)
        if (
            self._access_token
            and self._token_expires_at
            and now < self._token_expires_at - timedelta(seconds=60)
        ):
            return self._access_token

        if not self._settings.has_ebay_credentials:
            raise RuntimeError(
                "EBAY_CLIENT_ID and EBAY_CLIENT_SECRET are required for live Browse API calls."
            )

        raw_creds = f"{self._settings.ebay_client_id}:{self._settings.ebay_client_secret}".encode()
        basic = base64.b64encode(raw_creds).decode("ascii")
        response = await client.post(
            f"{self._settings.ebay_api_base_url}/identity/v1/oauth2/token",
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope",
            },
        )
        response.raise_for_status()
        payload = response.json()
        self._access_token = str(payload["access_token"])
        expires_in = int(payload.get("expires_in", 7200))
        self._token_expires_at = now + timedelta(seconds=expires_in)
        return self._access_token

    def _build_headers(self, token: str, zip_code: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": self._settings.ebay_marketplace_id,
            "X-EBAY-C-ENDUSERCTX": f"contextualLocation=country=US,zip={zip_code}",
            "Accept": "application/json",
        }

    def _build_filter_param(self, buying_filter: BuyingFilter) -> str:
        if buying_filter == "FIXED_PRICE":
            return "buyingOptions:{FIXED_PRICE}"
        if buying_filter == "AUCTION":
            return "buyingOptions:{AUCTION}"
        # Critical eBay gotcha: Browse defaults to FIXED_PRICE only unless AUCTION is explicit.
        return "buyingOptions:{AUCTION|FIXED_PRICE}"

    async def search_items(
        self,
        spec: SearchSpec,
        *,
        zip_code: str = "42001",
        buying_filter: BuyingFilter = "ALL",
        sort: str | None = None,
        limit: int = 50,
        since_watermark: datetime | None = None,
    ) -> list[Listing]:
        self._check_and_record_budget("browse")

        params: dict[str, str] = {
            "q": spec.normalized_query,
            "filter": self._build_filter_param(buying_filter),
            "limit": str(min(max(1, limit), 200)),
        }
        if sort:
            params["sort"] = sort
        if spec.ebay_category_ids:
            params["category_ids"] = ",".join(spec.ebay_category_ids[:3])

        async def _execute(client: httpx.AsyncClient) -> list[Listing]:
            token = await self._get_access_token(client)
            response = await client.get(
                f"{self._settings.ebay_api_base_url}/buy/browse/v1/item_summary/search",
                headers=self._build_headers(token, zip_code),
                params=params,
            )
            response.raise_for_status()
            data = response.json()
            summaries = data.get("itemSummaries") or []
            listings: list[Listing] = []
            for raw in summaries:
                listing = parse_browse_item_summary(raw)
                if (
                    since_watermark is not None
                    and listing.item_creation_date is not None
                    and listing.item_creation_date <= since_watermark
                ):
                    break
                listings.append(listing)
            return listings

        if self._external_client is not None:
            return await _execute(self._external_client)
        async with httpx.AsyncClient(timeout=20.0) as client:
            return await _execute(client)

    async def get_item_compact(
        self,
        item_id: str,
        *,
        zip_code: str = "42001",
    ) -> Listing | None:
        """Fast auction refresh via `GET /buy/browse/v1/item/{id}?fieldgroups=COMPACT`."""
        self._check_and_record_budget("browse_compact")

        async def _execute(client: httpx.AsyncClient) -> Listing | None:
            token = await self._get_access_token(client)
            response = await client.get(
                f"{self._settings.ebay_api_base_url}/buy/browse/v1/item/{item_id}",
                headers=self._build_headers(token, zip_code),
                params={"fieldgroups": "COMPACT"},
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return parse_browse_item_summary(response.json())

        if self._external_client is not None:
            return await _execute(self._external_client)
        async with httpx.AsyncClient(timeout=15.0) as client:
            return await _execute(client)


def load_fixture_payload() -> dict[str, Any]:
    """Load the bundled `sample_data.json` fixture file."""
    data_text = (
        resources.files("ebay_deal_finder.fixtures")
        .joinpath("sample_data.json")
        .read_text(encoding="utf-8")
    )
    loaded = json.loads(data_text)
    return loaded if isinstance(loaded, dict) else {}


def match_fixture_key(query: str, available_keys: list[str]) -> str | None:
    """Match a normalized query to the closest recorded fixture key."""
    cleaned = " ".join(query.lower().strip().split())
    if cleaned in available_keys:
        return cleaned

    compact_q = re.sub(r"[^a-z0-9]", "", cleaned)
    for key in available_keys:
        if compact_q == re.sub(r"[^a-z0-9]", "", key):
            return key

    query_tokens = set(re.findall(r"[a-z0-9]+", cleaned.replace("'", "")))
    best_key: str | None = None
    best_score = 0.0
    for key in available_keys:
        key_tokens = set(re.findall(r"[a-z0-9]+", key.replace("'", "")))
        if not key_tokens:
            continue
        overlap = len(query_tokens & key_tokens) / max(1, min(len(query_tokens), len(key_tokens)))
        if overlap > best_score and overlap >= 0.5:
            best_score = overlap
            best_key = key
    return best_key


class MockEbayBrowseClient:
    """Offline fixture-backed Browse client so demos & tests run with zero API keys."""

    def __init__(self, fixture_data: dict[str, Any] | None = None) -> None:
        self._data = fixture_data if fixture_data is not None else load_fixture_payload()

    @property
    def name(self) -> str:
        return "mock_ebay_browse"

    def _hydrate_listing(self, raw: dict[str, Any], now: datetime) -> Listing:
        created_ago = raw.get("created_minutes_ago")
        ends_in = raw.get("ends_in_minutes")
        creation_dt = (
            now - timedelta(minutes=float(created_ago)) if created_ago is not None else None
        )
        end_dt = now + timedelta(minutes=float(ends_in)) if ends_in is not None else None

        seller_raw = raw.get("seller") or {}
        return Listing(
            item_id=str(raw["item_id"]),
            title=str(raw["title"]),
            price=float(raw["price"]),
            shipping_cost=float(raw.get("shipping_cost", 0.0)),
            condition_raw=str(raw.get("condition_raw", "Used")),
            condition_tier=ConditionTier(str(raw.get("condition_tier", "used"))),
            buying_options=[
                BuyingOption(opt) for opt in raw.get("buying_options", ["FIXED_PRICE"])
            ],
            current_bid=float(raw["current_bid"]) if raw.get("current_bid") is not None else None,
            bid_count=int(raw.get("bid_count", 0)),
            unique_bidder_count=(
                int(raw["unique_bidder_count"])
                if raw.get("unique_bidder_count") is not None
                else None
            ),
            reserve_price_met=raw.get("reserve_price_met"),
            item_end_date=end_dt,
            item_creation_date=creation_dt,
            local_pickup_only=bool(raw.get("local_pickup_only", False)),
            item_location_zip=raw.get("item_location_zip"),
            distance_miles=(
                float(raw["distance_miles"]) if raw.get("distance_miles") is not None else None
            ),
            returns_accepted=bool(raw.get("returns_accepted", True)),
            seller=SellerInfo(
                username=str(seller_raw.get("username", "mock_seller")),
                feedback_percentage=float(seller_raw.get("feedback_percentage", 99.5)),
                feedback_score=int(seller_raw.get("feedback_score", 200)),
            ),
            item_web_url=str(raw.get("item_web_url", f"https://www.ebay.com/itm/{raw['item_id']}")),
            image_url=raw.get("image_url"),
        )

    async def search_items(
        self,
        spec: SearchSpec,
        *,
        zip_code: str = "42001",
        buying_filter: BuyingFilter = "ALL",
        sort: str | None = None,
        limit: int = 50,
        since_watermark: datetime | None = None,
    ) -> list[Listing]:
        del zip_code
        queries_map: dict[str, Any] = self._data.get("queries", {})
        matched_key = match_fixture_key(spec.normalized_query, list(queries_map.keys()))
        if matched_key is None:
            return []

        now = datetime.now(UTC)
        raw_items: list[dict[str, Any]] = queries_map[matched_key].get("active_listings", [])
        listings = [self._hydrate_listing(item, now) for item in raw_items]

        if buying_filter == "FIXED_PRICE":
            listings = [x for x in listings if x.has_buy_it_now]
        elif buying_filter == "AUCTION":
            listings = [x for x in listings if x.is_auction]

        if since_watermark is not None:
            listings = [
                x
                for x in listings
                if x.item_creation_date is None or x.item_creation_date > since_watermark
            ]

        if sort == "endingSoonest":
            listings.sort(key=lambda x: x.item_end_date or datetime.max.replace(tzinfo=UTC))
        elif sort == "newlyListed":
            listings.sort(
                key=lambda x: x.item_creation_date or datetime.min.replace(tzinfo=UTC),
                reverse=True,
            )

        return listings[:limit]

    async def get_item_compact(
        self,
        item_id: str,
        *,
        zip_code: str = "42001",
    ) -> Listing | None:
        del zip_code
        now = datetime.now(UTC)
        queries_map: dict[str, Any] = self._data.get("queries", {})
        for entry in queries_map.values():
            for raw in entry.get("active_listings", []):
                if str(raw.get("item_id")) == item_id:
                    return self._hydrate_listing(raw, now)
        return None
