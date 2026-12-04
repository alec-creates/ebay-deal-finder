"""Command-line interface for local checks, comp imports, and running the Discord bot."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from ebay_deal_finder.bot.discord_bot import DealFinderBot
from ebay_deal_finder.config import Settings
from ebay_deal_finder.models import CheckReport, ConditionTier
from ebay_deal_finder.service import build_service


def format_report_text(report: CheckReport) -> str:
    """Format a `CheckReport` cleanly for terminal output."""
    lines: list[str] = [
        f"=== eBay Deal Check: {report.spec.raw_query} ===",
        f"Category : {report.spec.category.value}",
        f"Location : ZIP {report.zip_code} ({report.radius_miles} mi pickup radius)",
        f"Providers: {', '.join(report.providers_used)}",
    ]
    if report.spec.exclude_keywords:
        lines.append(f"Excludes : {', '.join('-' + k for k in report.spec.exclude_keywords)}")
    lines.append("")

    lines.append("--- Sold Comp Percentiles (Landed Cost) ---")
    if report.comp_stats_by_condition:
        for tier, stats in report.comp_stats_by_condition.items():
            lines.append(
                f"  {tier.value:<15} n={stats.sample_size:<2} ({stats.confidence.value:<6} conf, "
                f"{stats.outliers_removed} outliers dropped) | "
                f"p25=${stats.p25:.2f}  median=${stats.p50:.2f}  p75=${stats.p75:.2f}"
            )
    else:
        lines.append("  No sold comps available.")
    lines.append("")

    lines.append(f"--- Top Scored Active Listings ({len(report.scored_deals)}) ---")
    for deal in report.scored_deals[:8]:
        listing = deal.listing
        ship = (
            "local pickup" if listing.local_pickup_only else f"+${listing.shipping_cost:.2f} ship"
        )
        lines.append(
            f"  [{deal.verdict.value.upper():<9}] Score {deal.score:5.1f}/100 | "
            f"${deal.landed_cost:.2f} landed (${listing.effective_base_price:.2f} {ship}) | "
            f"{deal.discount_pct:+.1f}% vs median"
        )
        lines.append(f"             {listing.title}")
        if deal.auction_eval is not None:
            ae = deal.auction_eval
            lines.append(
                f"             AUCTION ({ae.stage.value}): {ae.minutes_remaining:.0f}m left, "
                f"{listing.bid_count} bids | Max Recommended Bid: ${ae.max_recommended_bid:.2f}"
            )
        if deal.warnings:
            lines.append(f"             Warnings: {'; '.join(deal.warnings)}")
    lines.append("")

    if report.price_high_tip is not None:
        lines.append("--- Price-High Tip ---")
        lines.append(f"  {report.price_high_tip.summary}")
        for rec in report.price_high_tip.recommendations:
            lines.append(f"  * {rec}")
        lines.append("")

    if report.alternatives:
        lines.append("--- Suggested Alternatives ---")
        for alt in report.alternatives:
            lines.append(f"  * {alt.title} ({alt.query}) — {alt.rationale}")
        lines.append("")

    if report.external_links:
        lines.append("--- External Marketplace Links ---")
        for link in report.external_links:
            lines.append(f"  * {link.marketplace}: {link.url}")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ebay-deal-finder",
        description="Alert-only eBay deal-finding and auction-watch bot.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check_p = sub.add_parser("check", help="Run an on-demand deal check in the terminal.")
    check_p.add_argument("query", help="Item, part number, spec, or search idea")
    check_p.add_argument("--mock", action="store_true", help="Use recorded offline fixtures")
    check_p.add_argument("--zip", dest="zip_code", default=None, help="Override ZIP code")
    check_p.add_argument("--radius", type=int, default=None, help="Override pickup radius (mi)")
    check_p.add_argument("--max-price", type=float, default=None, help="Manual max landed price")

    import_p = sub.add_parser(
        "import-comps", help="Import manual sold comps from CSV, JSON, or prices."
    )
    import_p.add_argument("--query", required=True, help="Query these sold comps belong to")
    import_p.add_argument("--file", type=Path, default=None, help="Path to CSV or JSON file")
    import_p.add_argument(
        "--prices",
        default=None,
        help="Comma-separated landed sold prices (e.g. '1650,1750,1800')",
    )
    import_p.add_argument(
        "--condition",
        choices=[c.value for c in ConditionTier],
        default="used",
        help="Condition bucket for --prices import",
    )

    sub.add_parser("init-db", help="Initialize the local SQLite database.")

    export_p = sub.add_parser(
        "export-training-data",
        help="Export logged alerts, feature snapshots, and Discord feedback as JSONL.",
    )
    export_p.add_argument(
        "--out",
        type=Path,
        default=Path("training_data.jsonl"),
        help="Output JSONL file path",
    )
    export_p.add_argument(
        "--labeled-only",
        action="store_true",
        help="Export only rows with thumbs up/down feedback or a recorded outcome",
    )

    run_p = sub.add_parser("run", help="Start the Discord bot and tiered polling scheduler.")
    run_p.add_argument(
        "--mock", action="store_true", help="Use offline fixtures instead of live eBay API"
    )

    ui_p = sub.add_parser("ui", help="Start the local web dashboard and API server.")
    ui_p.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1)",
    )
    ui_p.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to listen on (default: 8000)",
    )
    ui_p.add_argument(
        "--mock",
        action="store_true",
        help="Run with offline mock fixtures (zero API keys required)",
    )
    ui_p.add_argument(
        "--no-seed-demo",
        action="store_true",
        help="Do not auto-seed sample watches/alerts when starting an empty mock-mode database",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = Settings()

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.command == "init-db":
        service = build_service(settings, force_mock=True)
        service.repo.close()
        print(f"Initialized SQLite database at {settings.database_path}")
        return 0

    if args.command == "check":
        service = build_service(settings, force_mock=args.mock)
        try:
            report = asyncio.run(
                service.check_query(
                    args.query,
                    zip_code=args.zip_code,
                    radius_miles=args.radius,
                    manual_max_landed=args.max_price,
                )
            )
            print(format_report_text(report))
        finally:
            service.repo.close()
        return 0

    if args.command == "import-comps":
        service = build_service(settings, force_mock=True)
        try:
            spec = service.normalizer.normalize(args.query)
            if args.file is not None:
                text = args.file.read_text(encoding="utf-8")
                if args.file.suffix.lower() == ".json":
                    count = service.manual_importer.import_from_json(spec.query_key, text)
                else:
                    count = service.manual_importer.import_from_csv(spec.query_key, text)
            elif args.prices:
                prices = [
                    float(p.replace("$", "").strip()) for p in args.prices.split(",") if p.strip()
                ]
                count = service.manual_importer.import_price_list(
                    spec.query_key,
                    prices,
                    condition_tier=ConditionTier(args.condition),
                )
            else:
                print("Provide either --file or --prices.", file=sys.stderr)
                return 2
            print(f"Imported {count} manual sold comps for '{spec.normalized_query}'.")
        finally:
            service.repo.close()
        return 0

    if args.command == "export-training-data":
        service = build_service(settings, force_mock=True)
        try:
            records = service.repo.list_alert_feedback(labeled_only=args.labeled_only, limit=10000)
            lines = [rec.model_dump_json() for rec in records]
            args.out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
            print(f"Exported {len(records)} alert feedback records to {args.out}")
        finally:
            service.repo.close()
        return 0

    if args.command == "run":
        if not settings.discord_bot_token.strip():
            print(
                "DISCORD_BOT_TOKEN is not set. Add it to .env (see README.md), "
                'or test locally without a bot token using: ebay-deal-finder check "..." --mock',
                file=sys.stderr,
            )
            return 1
        service = build_service(settings, force_mock=args.mock)
        bot = DealFinderBot(service=service)
        bot.run(settings.discord_bot_token)
        return 0

    if args.command == "ui":
        import uvicorn

        from ebay_deal_finder.web.app import create_app

        service = build_service(settings, force_mock=args.mock)
        use_mock = (
            args.mock or settings.mock_mode or service.browse_provider.name.startswith("mock")
        )
        app = create_app(
            service,
            seed_demo_if_empty=use_mock and not args.no_seed_demo,
            close_repo_on_shutdown=True,
        )
        mode_label = "mock fixtures" if use_mock else "live eBay Browse API"
        print(f"Starting eBay Deal Finder UI at http://{args.host}:{args.port} ({mode_label})")
        uvicorn.run(
            app,
            host=args.host,
            port=args.port,
            log_level=settings.log_level.lower(),
        )
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
