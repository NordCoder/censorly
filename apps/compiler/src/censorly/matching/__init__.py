"""Deterministic, explainable matching over the offline lexical graph."""

from .engine import Evidence, MatchEngine, MatchTarget
from .policy import MatchingPolicy

__all__ = ["Evidence", "MatchEngine", "MatchTarget", "MatchingPolicy"]
