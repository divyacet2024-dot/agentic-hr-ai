"""AnalyticsService for the Enterprise Analytics Dashboard (Phase 8).

Top-level orchestrator that composes the AnalyticsRepository (data access),
MetricsAggregator (aggregation), and DashboardDataProvider (payload assembly)
into a single dashboard endpoint surface.

Single responsibility (SOLID): orchestration ONLY. It has no business logic,
no I/O, and no HTTP. It delegates to the four approved components:
  - AnalyticsRepository (reads reusable services)
  - MetricsAggregator    (aggregation)
  - DashboardDataProvider (payload assembly)
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from services.analytics_repository import AnalyticsRepository, analytics_repository
from services.dashboard_data_provider import DashboardDataProvider, dashboard_data_provider


class AnalyticsService:
    """Orchestrator for analytics data collection and payload assembly."""

    def __init__(
        self,
        repository: Optional[AnalyticsRepository] = None,
        data_provider: Optional[DashboardDataProvider] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.repository = repository or analytics_repository
        self.data_provider = data_provider or dashboard_data_provider
        self.logger = logger or logging.getLogger(__name__)

    def get_overview(self) -> Dict[str, Any]:
        """Return the full analytics overview payload.

        Reads raw data from the reusable services, aggregates it, and assembles
        the final dashboard payload.
        """
        raw = self._collect_raw()
        return self.data_provider.assemble(raw)

    def get_recruiter_activity(self) -> Dict[str, Any]:
        """Return recruiter activity + voice AI usage summary."""
        from services.metrics_aggregator import build_recruiter_activity, build_voice_usage

        activity = self.repository.get_activity_events()
        voice = self.repository.get_voice_events()
        return {
            "recruiter_activity": build_recruiter_activity(activity),
            "voice_ai_usage": build_voice_usage(voice),
        }

    def get_health(self) -> Dict[str, Any]:
        """Return a health summary of the analytics data sources."""
        try:
            event_summary = self.repository.store.summary()
        except Exception:
            event_summary = {"total_events": 0, "by_type": {}}
        try:
            from mcp.audit_logger import audit_logger
            mcp_summary = audit_logger.summary()
        except Exception:
            mcp_summary = {}
        return {
            "status": "healthy",
            "event_store": event_summary,
            "mcp_audit": mcp_summary,
        }

    # ------------------------------------------------------------------ #
    # Private helpers                                                     #
    # ------------------------------------------------------------------ #

    def _collect_raw(self) -> Dict[str, Any]:
        """Collect all raw data needed for the overview payload."""
        resume_stats = self.repository.get_resume_stats()
        workflow_stats = self.repository.get_workflow_stats()
        semantic = self.repository.get_semantic_ranking_stats()
        workflow_events = self.repository.get_workflow_events()
        activity_events = self.repository.get_activity_events()
        voice_events = self.repository.get_voice_events()
        scheduling_events = self.repository.get_scheduling_events()
        rag_events = self.repository.get_rag_events()
        mcp_events = self.repository.get_mcp_events()
        rag = self.repository.get_rag_stats()

        return {
            "resume_stats": resume_stats,
            "workflow_stats": workflow_stats,
            "semantic_ranking": semantic,
            "workflow_events": workflow_events,
            "activity_events": activity_events,
            "voice_events": voice_events,
            "scheduling_events": scheduling_events,
            "rag_events": rag_events,
            "kb_stats": rag.get("knowledge_bases", []),
            "mcp_events": mcp_events,
        }


# Module-level singleton for reuse.
analytics_service = AnalyticsService()
