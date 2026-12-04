"""FastAPI application serving the local dashboard API and compiled React SPA."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from ebay_deal_finder import __version__
from ebay_deal_finder.engine.scoring import compute_comp_stats, remove_outliers_mad
from ebay_deal_finder.models import (
    AlertOutcome,
    CompStats,
    ConditionTier,
    FeedbackVote,
    SoldComp,
    WatchConfig,
    WatchPriority,
)
from ebay_deal_finder.service import DealFinderService
from ebay_deal_finder.web.schemas import (
    AlertFeedbackRequest,
    AlertItemResponse,
    AlertOutcomeRequest,
    AlertsListResponse,
    AlertsSummary,
    CheckRequest,
    CheckResponse,
    DemoSeedResponse,
    HealthResponse,
    ImportCompsRequest,
    ImportCompsResponse,
    RuntimeSettingsResponse,
    RuntimeSettingsUpdateRequest,
    SoldCompPoint,
    StoredCompItem,
    StoredCompQueryCount,
    StoredCompsResponse,
    WatchCreateRequest,
    WatchListResponse,
    WatchPollResponse,
    WatchUpdateRequest,
)

DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"

_EBAY_LEGACY_ID_RE = re.compile(r"^v1\|(\d+)\|")
_PRICE_TOKEN_RE = re.compile(r"[\s,;]+")


def _ebay_url_from_item_id(ebay_item_id: str) -> str | None:
    match = _EBAY_LEGACY_ID_RE.match(ebay_item_id)
    if match:
        return f"https://www.ebay.com/itm/{match.group(1)}"
    if ebay_item_id.isdigit():
        return f"https://www.ebay.com/itm/{ebay_item_id}"
    return None


def _tag_sold_comp_points(
    comps: list[SoldComp],
    mad_z_threshold: float,
) -> list[SoldCompPoint]:
    """Attach explicit `landed_cost` and MAD/IQR outlier flags per condition tier."""
    by_tier_indices: dict[ConditionTier, list[int]] = {}
    for idx, comp in enumerate(comps):
        by_tier_indices.setdefault(comp.condition_tier, []).append(idx)

    outlier_indices: set[int] = set()
    for indices in by_tier_indices.values():
        prices = [comps[i].landed_cost for i in indices]
        _, removed = remove_outliers_mad(prices, threshold=mad_z_threshold)
        for rel_idx in removed:
            outlier_indices.add(indices[rel_idx])

    return [
        SoldCompPoint(
            title=comp.title,
            price=comp.price,
            shipping_cost=comp.shipping_cost,
            landed_cost=comp.landed_cost,
            condition_tier=comp.condition_tier,
            sold_date=comp.sold_date,
            source=comp.source,
            local_pickup_only=comp.local_pickup_only,
            item_url=comp.item_url,
            is_outlier=idx in outlier_indices,
        )
        for idx, comp in enumerate(comps)
    ]


def _parse_prices_text(prices_text: str) -> list[float]:
    tokens = [tok.strip() for tok in _PRICE_TOKEN_RE.split(prices_text.strip()) if tok.strip()]
    prices: list[float] = []
    for token in tokens:
        cleaned = token.replace("$", "").replace(",", "")
        try:
            val = float(cleaned)
        except ValueError as exc:
            raise ValueError(f"Invalid price value: '{token}'") from exc
        if val <= 0:
            raise ValueError(f"Price must be positive: '{token}'")
        prices.append(val)
    return prices


def _is_mock_mode(service: DealFinderService) -> bool:
    return service.settings.mock_mode or service.browse_provider.name.startswith("mock")


async def seed_demo_data(service: DealFinderService) -> DemoSeedResponse:
    """Seed realistic sample watches and alerts when running in mock mode."""
    existing_watches = service.repo.list_watches(active_only=False)
    watches_created = 0
    watches: list[WatchConfig] = list(existing_watches)

    demo_specs: list[dict[str, object]] = [
        {
            "raw_query": "32GB DDR5 6000 CL30 RAM",
            "priority": WatchPriority.HOT,
            "manual_max_landed": 85.0,
            "extra_excludes": ["sodimm", "ecc"],
        },
        {
            "raw_query": "NA Miata hardtops",
            "priority": WatchPriority.HOT,
            "manual_max_landed": None,
            "extra_excludes": ["stand", "cover"],
        },
        {
            "raw_query": "NA01-R1-810",
            "priority": WatchPriority.NORMAL,
            "manual_max_landed": 80.0,
            "extra_excludes": [],
        },
        {
            "raw_query": "Arc'teryx Atom LT jacket M",
            "priority": WatchPriority.RELAXED,
            "manual_max_landed": 155.0,
            "extra_excludes": ["replica", "vest"],
        },
    ]

    existing_keys = {w.raw_query.lower() for w in existing_watches}
    for item in demo_specs:
        raw_q = str(item["raw_query"])
        if raw_q.lower() in existing_keys:
            continue
        priority = item["priority"]
        assert isinstance(priority, WatchPriority)
        max_price = item["manual_max_landed"]
        max_price_f = float(max_price) if isinstance(max_price, int | float) else None
        excludes = item["extra_excludes"]
        excludes_list = [str(x) for x in excludes] if isinstance(excludes, list) else []
        created = await service.create_watch(
            raw_q,
            priority=priority,
            manual_max_landed=max_price_f,
            extra_excludes=excludes_list,
        )
        watches.append(created)
        watches_created += 1

    # Temporarily bypass quiet hours during initial demo sweep so alerts populate at any hour
    prev_quiet = service.settings.quiet_hours_enabled
    service.settings.quiet_hours_enabled = False
    alerts_emitted = 0
    try:
        for watch in watches:
            if not watch.active:
                continue
            bin_events = await service.poll_watch_bin(watch)
            auc_events = await service.poll_watch_auctions(watch)
            alerts_emitted += len(bin_events) + len(auc_events)
    finally:
        service.settings.quiet_hours_enabled = prev_quiet

    # Add one sample feedback + outcome on the oldest alert if none are labeled yet
    if service.repo.count_alert_feedback(labeled_only=True) == 0:
        all_alerts = service.repo.list_alert_feedback(limit=10)
        if all_alerts:
            service.repo.record_alert_feedback(
                all_alerts[-1].id,
                FeedbackVote.THUMBS_UP,
                note="Clean local deal well below median",
            )
            service.repo.record_alert_outcome(
                all_alerts[-1].id,
                AlertOutcome.BOUGHT,
            )

    return DemoSeedResponse(watches_created=watches_created, alerts_emitted=alerts_emitted)


def create_app(
    service: DealFinderService,
    *,
    static_dir: Path | None = None,
    seed_demo_if_empty: bool = False,
    close_repo_on_shutdown: bool = False,
) -> FastAPI:
    """Build the FastAPI app wired to an existing `DealFinderService`."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if (
            seed_demo_if_empty
            and _is_mock_mode(service)
            and service.repo.count_watches(active_only=False) == 0
        ):
            await seed_demo_data(service)
        yield
        if close_repo_on_shutdown:
            service.repo.close()

    app = FastAPI(
        title="eBay Deal Finder",
        version=__version__,
        description="Alert-only local eBay deal finder API and dashboard.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _build_settings_response() -> RuntimeSettingsResponse:
        zip_code, radius_miles = service.get_location()
        s = service.settings
        return RuntimeSettingsResponse(
            zip_code=zip_code,
            radius_miles=radius_miles,
            timezone=s.timezone,
            quiet_hours_enabled=s.quiet_hours_enabled,
            quiet_hours_start=s.quiet_hours_start,
            quiet_hours_end=s.quiet_hours_end,
            quiet_hours_bypass_steals=s.quiet_hours_bypass_steals,
            quiet_hours_bypass_urgent_auctions=s.quiet_hours_bypass_urgent_auctions,
            rule_steal_discount_pct=s.rule_steal_discount_pct,
            rule_good_deal_discount_pct=s.rule_good_deal_discount_pct,
            rule_min_similarity=s.rule_min_similarity,
            rule_min_seller_feedback_pct=s.rule_min_seller_feedback_pct,
            rule_min_seller_feedback_score=s.rule_min_seller_feedback_score,
            realert_min_price_drop_pct=s.realert_min_price_drop_pct,
            mock_mode=_is_mock_mode(service),
            providers=[service.browse_provider.name, service.sold_provider.name],
            api_usage_today=service.repo.get_daily_api_usage("browse"),
            api_daily_budget=s.ebay_daily_call_budget,
        )

    @app.get("/api/health", response_model=HealthResponse)
    async def get_health() -> HealthResponse:
        zip_code, radius_miles = service.get_location()
        return HealthResponse(
            version=__version__,
            mock_mode=_is_mock_mode(service),
            providers=[service.browse_provider.name, service.sold_provider.name],
            zip_code=zip_code,
            radius_miles=radius_miles,
            active_watches=service.repo.count_watches(active_only=True),
            total_watches=service.repo.count_watches(active_only=False),
            total_alerts=service.repo.count_alert_feedback(labeled_only=False),
            labeled_alerts=service.repo.count_alert_feedback(labeled_only=True),
            api_usage_today=service.repo.get_daily_api_usage("browse"),
            api_daily_budget=service.settings.ebay_daily_call_budget,
        )

    @app.post("/api/check", response_model=CheckResponse)
    async def run_check(payload: CheckRequest) -> CheckResponse:
        report = await service.check_query(
            payload.query.strip(),
            zip_code=payload.zip_code,
            radius_miles=payload.radius_miles,
            allowed_conditions=payload.allowed_conditions,
            manual_max_landed=payload.manual_max_landed,
            extra_excludes=payload.extra_excludes,
            use_cache=False,
        )
        comp_points = _tag_sold_comp_points(
            report.sold_comps,
            mad_z_threshold=service.rules_config.mad_z_threshold,
        )
        return CheckResponse(
            spec=report.spec,
            zip_code=report.zip_code,
            radius_miles=report.radius_miles,
            comp_stats_by_condition=report.comp_stats_by_condition,
            sold_comps=comp_points,
            scored_deals=report.scored_deals,
            price_high_tip=report.price_high_tip,
            alternatives=report.alternatives,
            external_links=report.external_links,
            providers_used=report.providers_used,
            created_at=report.created_at,
        )

    @app.get("/api/watches", response_model=WatchListResponse)
    async def list_watches(
        active_only: bool = Query(default=False),
    ) -> WatchListResponse:
        watches = service.repo.list_watches(active_only=active_only)
        return WatchListResponse(watches=watches)

    @app.post("/api/watches", response_model=WatchConfig, status_code=201)
    async def create_watch(payload: WatchCreateRequest) -> WatchConfig:
        return await service.create_watch(
            payload.raw_query,
            priority=payload.priority,
            manual_max_landed=payload.manual_max_landed,
            condition_tiers=payload.condition_tiers,
            zip_code=payload.zip_code,
            radius_miles=payload.radius_miles,
            extra_excludes=payload.exclude_keywords,
        )

    @app.patch("/api/watches/{watch_id}", response_model=WatchConfig)
    async def update_watch(watch_id: int, payload: WatchUpdateRequest) -> WatchConfig:
        updated = service.repo.update_watch(
            watch_id,
            priority=payload.priority,
            manual_max_landed=payload.manual_max_landed,
            clear_manual_max=payload.clear_manual_max,
            condition_tiers=payload.condition_tiers,
            exclude_keywords=payload.exclude_keywords,
            add_excludes=payload.add_excludes,
            remove_excludes=payload.remove_excludes,
            zip_code=payload.zip_code,
            radius_miles=payload.radius_miles,
            active=payload.active,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Watch #{watch_id} not found.")
        return updated

    @app.delete("/api/watches/{watch_id}")
    async def delete_watch(watch_id: int) -> dict[str, bool]:
        deleted = service.repo.delete_watch(watch_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Watch #{watch_id} not found.")
        return {"deleted": True}

    @app.post("/api/watches/{watch_id}/poll", response_model=WatchPollResponse)
    async def poll_watch(watch_id: int) -> WatchPollResponse:
        watch = service.repo.get_watch(watch_id)
        if watch is None:
            raise HTTPException(status_code=404, detail=f"Watch #{watch_id} not found.")
        if not watch.active:
            raise HTTPException(
                status_code=400, detail=f"Watch #{watch_id} is paused. Resume it before polling."
            )
        bin_events = await service.poll_watch_bin(watch)
        auc_events = await service.poll_watch_auctions(watch)
        return WatchPollResponse(
            watch_id=watch_id,
            bin_alerts=len(bin_events),
            auction_alerts=len(auc_events),
            total_emitted=len(bin_events) + len(auc_events),
        )

    @app.get("/api/alerts", response_model=AlertsListResponse)
    async def list_alerts(
        labeled_only: bool = Query(default=False),
        verdict: str | None = Query(default=None),
        alert_type: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> AlertsListResponse:
        all_records = service.repo.list_alert_feedback(labeled_only=False, limit=500)
        thumbs_up = sum(1 for r in all_records if r.feedback == FeedbackVote.THUMBS_UP)
        thumbs_down = sum(1 for r in all_records if r.feedback == FeedbackVote.THUMBS_DOWN)
        labeled = sum(1 for r in all_records if r.feedback is not None or r.outcome is not None)
        outcomes: dict[str, int] = {}
        for rec in all_records:
            if rec.outcome is not None:
                outcomes[rec.outcome.value] = outcomes.get(rec.outcome.value, 0) + 1

        filtered = all_records
        if labeled_only:
            filtered = [r for r in filtered if r.feedback is not None or r.outcome is not None]
        if verdict:
            filtered = [r for r in filtered if r.verdict.value == verdict]
        if alert_type:
            filtered = [r for r in filtered if r.alert_type == alert_type]

        items = [
            AlertItemResponse.from_record(rec, _ebay_url_from_item_id(rec.ebay_item_id))
            for rec in filtered[:limit]
        ]
        return AlertsListResponse(
            alerts=items,
            summary=AlertsSummary(
                total=len(all_records),
                labeled=labeled,
                thumbs_up=thumbs_up,
                thumbs_down=thumbs_down,
                outcomes=outcomes,
            ),
        )

    @app.post("/api/alerts/{alert_id}/feedback", response_model=AlertItemResponse)
    async def record_feedback(
        alert_id: int,
        payload: AlertFeedbackRequest,
    ) -> AlertItemResponse:
        updated = service.repo.record_alert_feedback(
            alert_id,
            payload.vote,
            note=payload.note,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Alert #{alert_id} not found.")
        return AlertItemResponse.from_record(updated, _ebay_url_from_item_id(updated.ebay_item_id))

    @app.post("/api/alerts/{alert_id}/outcome", response_model=AlertItemResponse)
    async def record_outcome(
        alert_id: int,
        payload: AlertOutcomeRequest,
    ) -> AlertItemResponse:
        updated = service.repo.record_alert_outcome(
            alert_id,
            payload.outcome,
            note=payload.note,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Alert #{alert_id} not found.")
        return AlertItemResponse.from_record(updated, _ebay_url_from_item_id(updated.ebay_item_id))

    @app.get("/api/settings", response_model=RuntimeSettingsResponse)
    async def get_settings() -> RuntimeSettingsResponse:
        return _build_settings_response()

    @app.put("/api/settings", response_model=RuntimeSettingsResponse)
    async def update_settings(payload: RuntimeSettingsUpdateRequest) -> RuntimeSettingsResponse:
        if (
            payload.rule_steal_discount_pct is not None
            and payload.rule_good_deal_discount_pct is not None
            and payload.rule_steal_discount_pct <= payload.rule_good_deal_discount_pct
        ):
            raise HTTPException(
                status_code=422,
                detail="Steal discount threshold must be greater than Good Deal discount threshold.",
            )
        try:
            service.update_runtime_settings(
                zip_code=payload.zip_code,
                radius_miles=payload.radius_miles,
                timezone=payload.timezone,
                quiet_hours_enabled=payload.quiet_hours_enabled,
                quiet_hours_start=payload.quiet_hours_start,
                quiet_hours_end=payload.quiet_hours_end,
                quiet_hours_bypass_steals=payload.quiet_hours_bypass_steals,
                quiet_hours_bypass_urgent_auctions=payload.quiet_hours_bypass_urgent_auctions,
                rule_steal_discount_pct=payload.rule_steal_discount_pct,
                rule_good_deal_discount_pct=payload.rule_good_deal_discount_pct,
                rule_min_similarity=payload.rule_min_similarity,
                rule_min_seller_feedback_pct=payload.rule_min_seller_feedback_pct,
                rule_min_seller_feedback_score=payload.rule_min_seller_feedback_score,
                realert_min_price_drop_pct=payload.realert_min_price_drop_pct,
            )
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(
                status_code=422, detail=f"Unknown timezone: {payload.timezone}"
            ) from exc
        return _build_settings_response()

    @app.get("/api/comps", response_model=StoredCompsResponse)
    async def list_stored_comps(
        query: str | None = Query(default=None),
        limit: int = Query(default=150, ge=1, le=500),
    ) -> StoredCompsResponse:
        query_key: str | None = None
        if query and query.strip():
            query_key = service.normalizer.normalize(query.strip()).query_key
        rows = service.repo.list_sold_comps(query_key=query_key, limit=limit)
        queries = service.repo.list_sold_comp_queries()
        return StoredCompsResponse(
            comps=[
                StoredCompItem(
                    query_key=q_key,
                    title=comp.title,
                    price=comp.price,
                    shipping_cost=comp.shipping_cost,
                    landed_cost=comp.landed_cost,
                    condition_tier=comp.condition_tier,
                    sold_date=comp.sold_date,
                    source=comp.source,
                    local_pickup_only=comp.local_pickup_only,
                    item_url=comp.item_url,
                )
                for q_key, comp in rows
            ],
            queries=[StoredCompQueryCount(query_key=k, count=c) for k, c in queries],
        )

    @app.post("/api/comps/import", response_model=ImportCompsResponse)
    async def import_comps(payload: ImportCompsRequest) -> ImportCompsResponse:
        spec = service.normalizer.normalize(payload.query.strip())
        try:
            if payload.mode == "prices":
                if not payload.prices_text or not payload.prices_text.strip():
                    raise ValueError("Provide at least one price.")
                prices = _parse_prices_text(payload.prices_text)
                if not prices:
                    raise ValueError("Provide at least one valid price.")
                count = service.manual_importer.import_price_list(
                    spec.query_key,
                    prices,
                    condition_tier=payload.condition_tier,
                )
            elif payload.mode == "csv":
                if not payload.csv_text or not payload.csv_text.strip():
                    raise ValueError("Provide CSV content with a 'price' column.")
                count = service.manual_importer.import_from_csv(spec.query_key, payload.csv_text)
            else:
                if not payload.json_text or not payload.json_text.strip():
                    raise ValueError("Provide a JSON array of sold comp objects.")
                count = service.manual_importer.import_from_json(spec.query_key, payload.json_text)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        service.repo.invalidate_cached_comp_stats(spec.query_key)

        stored_comps = service.repo.get_sold_comps(spec.query_key, limit=200)
        stats_by_condition: dict[ConditionTier, CompStats] = {}
        for tier in ConditionTier:
            stats = compute_comp_stats(
                comps=stored_comps,
                condition_tier=tier,
                category=spec.category,
                rules_config=service.rules_config,
            )
            if stats is not None:
                stats_by_condition[tier] = stats

        return ImportCompsResponse(
            query_key=spec.query_key,
            normalized_query=spec.normalized_query,
            imported_count=count,
            comp_stats_by_condition=stats_by_condition,
        )

    @app.post("/api/demo/seed", response_model=DemoSeedResponse)
    async def trigger_demo_seed() -> DemoSeedResponse:
        if not _is_mock_mode(service):
            raise HTTPException(
                status_code=403,
                detail="Demo seeding is only available in mock mode.",
            )
        return await seed_demo_data(service)

    resolved_static = (static_dir or DEFAULT_STATIC_DIR).resolve()
    assets_dir = resolved_static / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", response_model=None)
    async def serve_spa(full_path: str) -> FileResponse | HTMLResponse:
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API route not found.")

        index_file = resolved_static / "index.html"
        if not index_file.is_file():
            return HTMLResponse(
                content=(
                    "<!doctype html><html><body style='font-family:system-ui;background:#0b1120;"
                    "color:#e2e8f0;padding:2rem;max-width:640px;margin:auto'>"
                    "<h1>eBay Deal Finder Web UI</h1>"
                    "<p>The API is running at <code>/api/health</code>, but the frontend bundle "
                    "has not been built yet.</p>"
                    "<pre style='background:#1e293b;padding:1rem;border-radius:8px'>"
                    "cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>"
                    "</body></html>"
                ),
                status_code=200,
            )

        if full_path:
            candidate = (resolved_static / full_path).resolve()
            if candidate.is_relative_to(resolved_static) and candidate.is_file():
                return FileResponse(candidate)

        return FileResponse(index_file)

    return app
