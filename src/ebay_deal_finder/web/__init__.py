"""Local FastAPI dashboard API and static SPA server."""

from ebay_deal_finder.web.app import create_app, seed_demo_data

__all__ = ["create_app", "seed_demo_data"]
