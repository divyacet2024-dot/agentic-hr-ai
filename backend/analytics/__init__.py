"""Analytics package for the Enterprise Analytics Dashboard (Phase 8).

Exposes the lightweight `EventStore` (telemetry log) and the top-level
`AnalyticsService` orchestrator. This package is additive: it only reads from
existing services and records telemetry; it never modifies business logic.
"""
from __future__ import annotations

from analytics.event_store import EventStore, event_store
from services.analytics_service import AnalyticsService

analytics_service = AnalyticsService()

__all__ = [
    "EventStore",
    "event_store",
    "AnalyticsService",
    "analytics_service",
]
