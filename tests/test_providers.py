"""Tests for eBay Browse API client (via respx) and swappable SoldCompsProvider adapters."""

from __future__ import annotations

import httpx
import pytest
import respx

from ebay_deal_finder.config import Settings
from ebay_deal_finder.engine.normalizer import QueryNormalizer
from ebay_deal_finder.models import BuyingOption, ConditionTier
from ebay_deal_finder.providers.ebay_browse import (
    ApiBudgetExceededError,
    EbayBrowseClient,
    MockEbayBrowseClient,
)
from ebay_deal_finder.providers.sold_comps import (
    CompositeSoldCompsProvider,
    ManualImportSoldCompsProvider,
    MockSoldCompsProvider,
    ObserveToEndSoldCompsProvider,
    ThirdPartyHttpSoldCompsProvider,
)
from ebay_deal_finder.storage.repository import DatabaseRepository


@respx.mock
async def test_ebay_browse_client_oauth_headers_auction_filter_and_compact() -> None:
    repo = DatabaseRepository(":memory:")
    repo.init_db()
    settings = Settings(
        ebay_client_id="test-client-id",
        ebay_client_secret="test-client-secret",
        ebay_daily_call_budget=5,
    )

    token_route = respx.post("https://api.ebay.com/identity/v1/oauth2/token").mock(
        return_value=httpx.Response(200, json={"access_token": "tok-123", "expires_in": 7200})
    )
    search_route = respx.get("https://api.ebay.com/buy/browse/v1/item_summary/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "itemSummaries": [
                    {
                        "itemId": "v1|111|0",
                        "title": "G.SKILL 32GB DDR5 6000 CL30 RAM",
                        "price": {"value": "79.00", "currency": "USD"},
                        "shippingOptions": [{"shippingCost": {"value": "5.00"}}],
                        "buyingOptions": ["FIXED_PRICE", "BEST_OFFER"],
                        "condition": "Used",
                        "conditionId": "3000",
                        "seller": {
                            "username": "parts_ky",
                            "feedbackPercentage": "99.5",
                            "feedbackScore": 220,
                        },
                        "itemWebUrl": "https://www.ebay.com/itm/111",
                    }
                ]
            },
        )
    )
    compact_route = respx.get("https://api.ebay.com/buy/browse/v1/item/v1|222|0").mock(
        return_value=httpx.Response(
            200,
            json={
                "itemId": "v1|222|0",
                "title": "Corsair 32GB DDR5 6000 CL30",
                "currentBidPrice": {"value": "61.00", "currency": "USD"},
                "bidCount": 5,
                "uniqueBidderCount": 3,
                "reservePriceMet": True,
                "buyingOptions": ["AUCTION"],
                "itemEndDate": "2026-12-03T20:15:00Z",
                "shippingOptions": [{"shippingCost": {"value": "6.00"}}],
                "itemWebUrl": "https://www.ebay.com/itm/222",
            },
        )
    )

    spec = QueryNormalizer().normalize("32GB DDR5 6000 CL30 RAM")
    async with httpx.AsyncClient() as http_client:
        client = EbayBrowseClient(settings=settings, repo=repo, http_client=http_client)
        listings = await client.search_items(spec, zip_code="42001", buying_filter="ALL")
        compact = await client.get_item_compact("v1|222|0", zip_code="42001")

    assert token_route.call_count == 1  # cached across search + compact
    assert search_route.call_count == 1
    req = search_route.calls[0].request
    assert req.url.params.get("filter") == "buyingOptions:{AUCTION|FIXED_PRICE}"
    assert req.headers["X-EBAY-C-ENDUSERCTX"] == "contextualLocation=country=US,zip=42001"
    assert len(listings) == 1
    assert listings[0].landed_cost == 84.0
    assert BuyingOption.BEST_OFFER in listings[0].buying_options

    assert compact_route.call_count == 1
    assert "fieldgroups=COMPACT" in str(compact_route.calls[0].request.url)
    assert compact is not None
    assert compact.current_bid == 61.0
    assert compact.bid_count == 5
    repo.close()


@respx.mock
async def test_ebay_browse_daily_budget_guard() -> None:
    repo = DatabaseRepository(":memory:")
    repo.init_db()
    repo.increment_api_usage("browse", 2)
    settings = Settings(
        ebay_client_id="id",
        ebay_client_secret="secret",
        ebay_daily_call_budget=2,
    )
    client = EbayBrowseClient(settings=settings, repo=repo)
    spec = QueryNormalizer().normalize("NA01-R1-810")
    with pytest.raises(ApiBudgetExceededError):
        await client.search_items(spec)
    repo.close()


@respx.mock
async def test_sold_comps_providers_manual_csv_json_third_party_and_composite() -> None:
    repo = DatabaseRepository(":memory:")
    repo.init_db()
    spec = QueryNormalizer().normalize("NA Miata hardtops")

    manual = ManualImportSoldCompsProvider(repo)
    csv_data = (
        "title,price,shipping,condition,sold_date\n"
        "NA Miata OEM Hardtop Red,1725,0,Used,2026-11-20T00:00:00Z\n"
        "NA Miata OEM Hardtop Black,1800,0,Used,2026-11-25T00:00:00Z\n"
    )
    assert manual.import_from_csv(spec.query_key, csv_data) == 2

    json_data = (
        '[{"title": "NA Miata Hardtop White", "price": 1790, "shipping": 0, "condition": "Used"}]'
    )
    assert manual.import_from_json(spec.query_key, json_data) == 1

    assert manual.import_price_list(spec.query_key, [1680.0, 1740.0], ConditionTier.USED) == 2
    manual_comps = await manual.get_sold_comps(spec)
    assert len(manual_comps) == 5

    # Mocked optional 3rd-party HTTP adapter
    respx.get("https://comps.example/v1/sales").mock(
        return_value=httpx.Response(
            200,
            json={
                "sales": [
                    {
                        "title": "NA Miata Hardtop Silver",
                        "price": 1810,
                        "shipping": 0,
                        "condition": "Used",
                    }
                ]
            },
        )
    )
    async with httpx.AsyncClient() as http_client:
        third_party = ThirdPartyHttpSoldCompsProvider(
            api_url="https://comps.example/v1/sales",
            api_key="demo-key",
            http_client=http_client,
        )
        composite = CompositeSoldCompsProvider(
            [manual, ObserveToEndSoldCompsProvider(repo), third_party, MockSoldCompsProvider()]
        )
        all_comps = await composite.get_sold_comps(spec, limit=30)

    sources = {c.source for c in all_comps}
    assert {"manual", "third_party", "mock"} <= sources

    # Verify graceful fallback when 3rd-party returns 500
    respx.get("https://broken.example/v1/sales").mock(return_value=httpx.Response(500))
    async with httpx.AsyncClient() as http_client:
        broken = ThirdPartyHttpSoldCompsProvider(
            api_url="https://broken.example/v1/sales",
            api_key="demo-key",
            http_client=http_client,
        )
        assert await broken.get_sold_comps(spec) == []

    # Verify MockEbayBrowseClient works across queries
    browse = MockEbayBrowseClient()
    items = await browse.search_items(spec, buying_filter="FIXED_PRICE")
    assert len(items) >= 2
    assert await browse.get_item_compact("v1|395002001|0") is not None
    repo.close()
