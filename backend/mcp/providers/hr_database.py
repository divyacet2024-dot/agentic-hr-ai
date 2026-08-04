"""HR Database provider (fallback for the HR Database MCP server).

Implements the HR Database MCP tool contract using an in-memory candidate
store. Single source of truth for the local database path.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class HRDatabaseProvider:
    """Local fallback for the HR Database MCP server (in-memory candidate store)."""

    def __init__(self) -> None:
        self._candidates: List[Dict[str, Any]] = []

    def upsert_candidate(self, candidate: Dict[str, Any]) -> Dict[str, Any]:
        email = candidate.get("email", "")
        if email:
            self._candidates = [c for c in self._candidates if c.get("email") != email]
        self._candidates.append(candidate)
        return {"candidate": candidate, "source": "fallback_hr_database"}

    def query_candidates(self, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        filters = filters or {}
        results = list(self._candidates)
        if filters.get("role"):
            role = filters["role"].lower()
            results = [c for c in results if role in str(c.get("role", "")).lower()]
        if filters.get("location"):
            loc = filters["location"].lower()
            results = [c for c in results if loc in str(c.get("location", "")).lower()]
        return {"candidates": results, "source": "fallback_hr_database"}


# Module-level singleton for reuse.
hr_database_provider = HRDatabaseProvider()
