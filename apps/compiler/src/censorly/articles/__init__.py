"""Revision-aware article acquisition; no network during gameplay."""
from .model import Article
from .wikipedia import fetch_article

__all__ = ["Article","fetch_article"]
