"""Tests for the local FastAPI dashboard API and SPA serving."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ebay_deal_finder.cli import build_parser
from ebay_deal_finder.config import Settings
from ebay_deal_finder.service import build_service
from ebay_deal_finder.web.app import create_app


def _make_client(tmp_path: Path, *, static_dir: Path | None = None) -> tuple[TestClient, Path]:
    db_path = tmp_path / "web_test.db"
    settings = Settings(
        mock_mode=True,
        database_path=db_path,
        quiet_hours_enabled=False,
    )
    service = build_service(settings, force_mock=True)
    app = create_app(
        service,
        static_dir=static_dir or (tmp_path / "no_static"),
        close_repo_on_shutdown=True,
    )
    return TestClient(app), db_path


def test_health_and_check_endpoint_returns_comps_deals_and_rule_breakdown(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        health = client.get("/api/health")
        assert health.status_code == 200
        hdata = health.json()
        assert hdata["status"] == "ok"
        assert hdata["mock_mode"] is True
        assert hdata["alert_only"] is True
        assert hdata["zip_code"] == "42001"
        assert hdata["radius_miles"] == 20

        resp = client.post("/api/check", json={"query": "32GB DDR5 6000 CL30 RAM"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["spec"]["category"] == "pc_hardware"
        assert data["spec"]["specs"]["capacity"] == "32GB"
        assert len(data["sold_comps"]) >= 10
        assert any(c["is_outlier"] for c in data["sold_comps"])
        assert "used" in data["comp_stats_by_condition"]
        assert len(data["scored_deals"]) >= 2

        # Transparent score breakdown & auction Max Recommended Bid
        bin_deals = [
            d for d in data["scored_deals"] if d["listing"]["buying_options"] != ["AUCTION"]
        ]
        auc_deals = [d for d in data["scored_deals"] if d["auction_eval"] is not None]
        assert bin_deals
        assert auc_deals
        assert len(bin_deals[0]["rule_breakdown"]) >= 1
        assert bin_deals[0]["rule_breakdown"][0]["rule"] == "base_discount_score"
        assert auc_deals[0]["auction_eval"]["max_recommended_bid"] > 0
        assert any(link["marketplace"] == "PCPartPicker" for link in data["external_links"])

        # Price-high tip on Arc'teryx Atom LT jacket M fixture
        jacket = client.post("/api/check", json={"query": "Arc'teryx Atom LT jacket M"})
        assert jacket.status_code == 200
        jdata = jacket.json()
        assert jdata["price_high_tip"] is not None
        assert jdata["price_high_tip"]["premium_pct"] > 15.0
        assert len(jdata["alternatives"]) >= 2


def test_watchlist_crud_pause_poll_and_alerts_feedback_lifecycle(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        # Create watch
        created = client.post(
            "/api/watches",
            json={
                "raw_query": "32GB DDR5 6000 CL30 RAM",
                "priority": "hot",
                "manual_max_landed": 85.0,
                "condition_tiers": ["used", "open_box_refurb"],
                "exclude_keywords": ["sodimm"],
                "zip_code": "42001",
                "radius_miles": 25,
            },
        )
        assert created.status_code == 201
        watch = created.json()
        watch_id = watch["id"]
        assert watch["priority"] == "hot"
        assert watch["manual_max_landed"] == 85.0
        assert "sodimm" in watch["exclude_keywords"]
        assert watch["condition_tiers"] == ["used", "open_box_refurb"]

        # Poll watch to emit alerts into feed
        polled = client.post(f"/api/watches/{watch_id}/poll")
        assert polled.status_code == 200
        assert polled.json()["total_emitted"] >= 1

        # List alerts & record Good/Bad feedback + outcome
        alerts_resp = client.get("/api/alerts")
        assert alerts_resp.status_code == 200
        alerts_data = alerts_resp.json()
        assert alerts_data["summary"]["total"] >= 1
        first_alert = alerts_data["alerts"][0]
        assert first_alert["ebay_url"].startswith("https://www.ebay.com/itm/")

        fb = client.post(
            f"/api/alerts/{first_alert['id']}/feedback",
            json={"vote": "thumbs_up", "note": "Great landed cost"},
        )
        assert fb.status_code == 200
        assert fb.json()["feedback"] == "thumbs_up"

        out = client.post(
            f"/api/alerts/{first_alert['id']}/outcome",
            json={"outcome": "bought", "note": "Picked up right away"},
        )
        assert out.status_code == 200
        assert out.json()["outcome"] == "bought"

        # Pause watch, verify poll is rejected while paused, then edit & resume
        paused = client.patch(f"/api/watches/{watch_id}", json={"active": False})
        assert paused.status_code == 200
        assert paused.json()["active"] is False

        poll_paused = client.post(f"/api/watches/{watch_id}/poll")
        assert poll_paused.status_code == 400

        edited = client.patch(
            f"/api/watches/{watch_id}",
            json={
                "active": True,
                "priority": "relaxed",
                "clear_manual_max": True,
                "exclude_keywords": ["ecc", "laptop"],
            },
        )
        assert edited.status_code == 200
        edata = edited.json()
        assert edata["active"] is True
        assert edata["priority"] == "relaxed"
        assert edata["manual_max_landed"] is None
        assert edata["pricing_mode"] == "auto_percentile"
        assert edata["exclude_keywords"] == ["ecc", "laptop"]

        # Delete watch
        deleted = client.delete(f"/api/watches/{watch_id}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True
        assert client.get("/api/watches").json()["watches"] == []


def test_settings_update_persists_across_service_restarts(tmp_path: Path) -> None:
    client, db_path = _make_client(tmp_path)
    with client:
        initial = client.get("/api/settings")
        assert initial.status_code == 200
        assert initial.json()["zip_code"] == "42001"
        assert initial.json()["radius_miles"] == 20

        # Invalid thresholds rejected
        bad = client.put(
            "/api/settings",
            json={"rule_steal_discount_pct": 12.0, "rule_good_deal_discount_pct": 18.0},
        )
        assert bad.status_code == 422

        updated = client.put(
            "/api/settings",
            json={
                "zip_code": "37201",
                "radius_miles": 45,
                "timezone": "America/New_York",
                "quiet_hours_enabled": True,
                "quiet_hours_start": 22,
                "quiet_hours_end": 6,
                "rule_steal_discount_pct": 30.0,
                "rule_good_deal_discount_pct": 18.0,
                "rule_min_similarity": 0.42,
                "rule_min_seller_feedback_pct": 98.5,
                "rule_min_seller_feedback_score": 25,
                "realert_min_price_drop_pct": 10.0,
            },
        )
        assert updated.status_code == 200
        udata = updated.json()
        assert udata["zip_code"] == "37201"
        assert udata["radius_miles"] == 45
        assert udata["rule_steal_discount_pct"] == 30.0

    # Rebuild service against the same SQLite DB and verify persistence
    reloaded_service = build_service(
        Settings(mock_mode=True, database_path=db_path), force_mock=True
    )
    try:
        assert reloaded_service.get_location() == ("37201", 45)
        assert reloaded_service.settings.timezone == "America/New_York"
        assert reloaded_service.settings.quiet_hours_start == 22
        assert reloaded_service.rules_config.steal_discount_pct == 30.0
        assert reloaded_service.rules_config.min_seller_feedback_score == 25
    finally:
        reloaded_service.repo.close()


def test_import_comps_prices_csv_and_list(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        res_prices = client.post(
            "/api/comps/import",
            json={
                "query": "Sony A7 IV",
                "mode": "prices",
                "prices_text": "$1650, $1700, 1725\n1680, 1750",
                "condition_tier": "used",
            },
        )
        assert res_prices.status_code == 200
        pdata = res_prices.json()
        assert pdata["imported_count"] == 5
        assert "used" in pdata["comp_stats_by_condition"]
        assert pdata["comp_stats_by_condition"]["used"]["sample_size"] == 5

        csv_body = (
            "title,price,shipping,condition,sold_date\n"
            "Sony A7 IV Body Used,1690,15,Used,2026-11-28\n"
            "Sony A7 IV Body Excellent,1740,0,Used,2026-11-30\n"
        )
        res_csv = client.post(
            "/api/comps/import",
            json={"query": "Sony A7 IV", "mode": "csv", "csv_text": csv_body},
        )
        assert res_csv.status_code == 200
        assert res_csv.json()["imported_count"] == 2
        assert res_csv.json()["comp_stats_by_condition"]["used"]["sample_size"] == 7

        listed = client.get("/api/comps", params={"query": "Sony A7 IV"})
        assert listed.status_code == 200
        assert len(listed.json()["comps"]) == 7
        assert listed.json()["queries"][0]["count"] == 7


def test_spa_serving_and_cli_ui_localhost_default(tmp_path: Path) -> None:
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text(
        "<html><body>Dashboard SPA</body></html>", encoding="utf-8"
    )

    client, _ = _make_client(tmp_path, static_dir=static_dir)
    with client:
        root = client.get("/")
        assert root.status_code == 200
        assert "Dashboard SPA" in root.text

        # Unknown client-side route returns index.html, unknown /api/* returns 404
        spa_route = client.get("/watchlist")
        assert spa_route.status_code == 200
        assert "Dashboard SPA" in spa_route.text

        missing_api = client.get("/api/does-not-exist")
        assert missing_api.status_code == 404

    parser = build_parser()
    args = parser.parse_args(["ui", "--mock"])
    assert args.host == "127.0.0.1"
    assert args.port == 8000
    assert args.mock is True


def test_force_mock_mode_detection_and_demo_seeding(tmp_path: Path) -> None:
    db_path = tmp_path / "seeded.db"
    settings = Settings(database_path=db_path, mock_mode=False)
    service = build_service(settings, force_mock=True)
    app = create_app(service, seed_demo_if_empty=True, close_repo_on_shutdown=True)

    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["mock_mode"] is True
        assert health["active_watches"] >= 4
        assert health["total_alerts"] >= 1
        assert health["labeled_alerts"] >= 1
