"""Offline context-based word sense selection."""

from .resolver import ContextResolver, Resolution, ResolverPolicy, resolve_document

__all__ = ["ContextResolver", "Resolution", "ResolverPolicy", "resolve_document"]
