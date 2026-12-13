"""DashboardDataProvider for the Enterprise Analytics Dashboard (Phase 8).

Assembles the final structured dashboard payload consumed by the frontend.

Single responsibility (SOLID): payload assembly ONLY. It composes aggregations
produced by `MetricsAggregator` and raw reads produced by
`AnalyticsRepository` into a single dict that the API router returns.

No business logic or I/O lives here; this module is pure composition.
"""
from __future__ import annotations

import time
from typing import Any, Dict

from services.metrics_aggregator import (
    build_candidate_pipeline,
    build_department_stats,
    build_hiring_funnel,
    build_hiring_trends,
    build_interview_stats,
    build_mcp_usage,
    build_rag_stats,
    build_recruiter_activity,
    build_semantic_ranking_stats,
    build_time_to_hire,
    build_voice_usage,
)


class DashboardDataProvider:
    """Assembles the full analytics dashboard payload."""

    def assemble(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        """Compose raw reads into the final dashboard payload.

        Args:
            raw: A dict produced by `AnalyticsService` with keys:
                resume_stats, workflow_stats, semantic_ranking,
                workflow_events, activity_events, voice_events,
                scheduling_events, rag_events, kb_stats, mcp_events.

        Returns:
            A structured dashboard payload with all 13 metric groups.
        """
        resume_stats = raw.get("resume_stats") or {}
        workflow_stats = raw.get("workflow_stats") or {}
        ranked = raw.get("ranked_candidates") or []
        workflow_events = raw.get("workflow_events") or []
        activity_events = raw.get("activity_events") or []
        voice_events = raw.get("voice_events") or []
        scheduling_events = raw.get("scheduling_events") or []
        rag_events = raw.get("rag_events") or []
        kb_stats = raw.get("kb_stats") or []
        mcp_events = raw.get("mcp_events") or []

        # If a pre-computed semantic summary is provided, use it directly;
        # otherwise derive it from the ranked_candidates list.
        semantic = raw.get("semantic_ranking") or build_semantic_ranking_stats(ranked)

        return {
            "generated_at": time.time(),
            "hiring_funnel": build_hiring_funnel(resume_stats, workflow_stats),
            "candidate_pipeline": build_candidate_pipeline(workflow_events),
            "resume_processing": {
                "applicants": resume_stats.get("applicants", 0),
                "parsed": resume_stats.get("parsed", 0),
                "failed": resume_stats.get("failed", 0),
                "matched": resume_stats.get("matched", 0),
            },
            "ai_score_distribution": semantic.get("score_distribution", []),
            "semantic_ranking": {
                "total_candidates": semantic.get("total_candidates", 0),
                "eligible_count": semantic.get("eligible_count", 0),
                "average_score": semantic.get("average_score", 0),
                "average_semantic_score": semantic.get("average_semantic_score", 0),
            },
            "recruiter_activity": build_recruiter_activity(activity_events),
            "interview_scheduling": build_interview_stats(scheduling_events),
            "voice_ai_usage": build_voice_usage(voice_events),
            "rag_query_stats": build_rag_stats(rag_events, kb_stats),
            "mcp_tool_usage": build_mcp_usage(mcp_events),
            "time_to_hire": build_time_to_hire(workflow_events),
            "department_wise_hiring": build_department_stats(workflow_events),
            "hiring_trends": build_hiring_trends(workflow_events),
            "kpis": self._build_kpis(resume_stats, workflow_stats, semantic, workflow_events),
        }

    # ------------------------------------------------------------------ #
    # KPI summary                                                         #
    # ------------------------------------------------------------------ #

    def _build_kpis(
        self,
        resume_stats: Dict[str, Any],
        workflow_stats: Dict[str, Any],
        semantic: Dict[str, Any],
        workflow_events: list,
    ) -> list:
        """Build the top KPI cards shown at the top of the dashboard."""
        time_to_hire = build_time_to_hire(workflow_events)
        return [
            {
                "label": "Candidates processed",
                "value": resume_stats.get("applicants", 0),
                "delta": "+0%",
            },
            {
                "label": "Shortlisted",
                "value": workflow_stats.get("shortlisted", 0),
                "delta": "+0%",
            },
            {
                "label": "Interview-ready",
                "value": workflow_stats.get("interviewed", 0),
                "delta": "+0%",
            },
            {
                "label": "Avg AI match score",
                "value": f"{semantic.get('average_score', 0)}%",
                "delta": "+0%",
            },
            {
                "label": "Avg time-to-hire",
                "value": f"{time_to_hire.get('average_days', 0)}d",
                "delta": "+0%",
            },
            {
                "label": "MCP tool calls",
                "value": sum(1 for _ in workflow_events),
                "delta": "+0%",
            },
        ]


# Module-level singleton for reuse.
dashboard_data_provider = DashboardDataProvider()
