"""SQLite persistence layer (WAL mode) using SQLAlchemy 2.0."""

from ebay_deal_finder.storage.repository import DatabaseRepository
from ebay_deal_finder.storage.tables import Base

__all__ = ["Base", "DatabaseRepository"]
