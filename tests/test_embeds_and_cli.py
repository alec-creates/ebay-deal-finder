"""Tests for Discord embeds and CLI commands (`check`, `import-comps`, `export-training-data`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ebay_deal_finder.bot.embeds import (
    build_alert_embed,
    build_check_embeds,
    build_watch_list_embed,
)
from ebay_deal_finder.cli import main as cli_main
from ebay_deal_finder.config import Settings
from ebay_deal_finder.models import FeedbackVote
from ebay_deal_finder.service import build_service


async def test_discord_embeds_are_alert_only_and_include_max_bid_and_alert_id(
    tmp_path: Path,
) -> None:
    settings = Settings(
        mock_mode=True, database_path=tmp_path / "embeds.db", quiet_hours_enabled=False
    )
    service = build_service(settings, force_mock=True)
    try:
        report = await service.check_query("32GB DDR5 6000 CL30 RAM")
        embeds = build_check_embeds(report)
        assert len(embeds) == 1
        embed = embeds[0]
        assert embed.title is not None and "32GB DDR5 6000 CL30 RAM" in embed.title
        assert embed.footer.text is not None and "Alert-only" in embed.footer.text
        field_values = "\n".join(f.value or "" for f in embed.fields)
        assert "Max Recommended Bid" in field_values
        assert "PCPartPicker" in field_values

        watch = await service.create_watch("32GB DDR5 6000 CL30 RAM")
        list_embed = build_watch_list_embed([watch], "42001", 20)
        assert list_embed.description is not None and "42001" in list_embed.description

        events = await service.poll_watch_auctions(watch)
        assert len(events) == 1
        alert_embed = build_alert_embed(events[0])
        assert alert_embed.footer.text is not None
        assert f"Alert #{events[0].alert_log_id}" in alert_embed.footer.text
        assert "never auto-bids" in alert_embed.footer.text
    finally:
        service.repo.close()


def test_cli_check_import_and_export_training_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "cli.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("MOCK_MODE", "true")

    assert cli_main(["init-db"]) == 0
    assert cli_main(["check", "NA Miata hardtops", "--mock"]) == 0
    out = capsys.readouterr().out
    assert "ZIP 42001 (20 mi pickup radius)" in out
    assert "Miata.net Classifieds" in out

    assert (
        cli_main(
            [
                "import-comps",
                "--query",
                "Sony A7 IV",
                "--prices",
                "1650,1700,1750,1725,1680",
            ]
        )
        == 0
    )
    assert "Imported 5 manual sold comps" in capsys.readouterr().out

    # Seed one feedback row and export JSONL
    service = build_service(
        Settings(database_path=db_path, mock_mode=True, quiet_hours_enabled=False)
    )
    try:
        import asyncio

        watch = asyncio.run(service.create_watch("32GB DDR5 6000 CL30 RAM"))
        events = asyncio.run(service.poll_watch_bin(watch))
        assert events and events[0].alert_log_id is not None
        service.repo.record_alert_feedback(events[0].alert_log_id, FeedbackVote.THUMBS_UP)
    finally:
        service.repo.close()

    jsonl_path = tmp_path / "training.jsonl"
    assert cli_main(["export-training-data", "--out", str(jsonl_path), "--labeled-only"]) == 0
    lines = [line for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["feedback"] == "thumbs_up"
    assert parsed["features"]["category"] == "pc_hardware"
