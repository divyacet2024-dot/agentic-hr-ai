"""Unit tests for the Enterprise Analytics Dashboard (Phase 8).

Validates the AnalyticsService, DashboardDataProvider, MetricsAggregator, and
EventStore. These tests are deterministic and do not require API keys:
  - EventStore: record + query + summary.
  - MetricsAggregator funnels/distributions/trends.
  - AnalyticsService overview payload contains all 13 metric groups.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analytics.event_store import EventStore
from services.metrics_aggregator import (
    build_hiring_funnel,
    build_mcp_usage,
    build_semantic_ranking_stats,
    build_time_to_hire,
    build_voice_usage,
)
from services.dashboard_data_provider import DashboardDataProvider
from services.analytics_service import AnalyticsService


def test_event_store_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        store = EventStore(store_root=Path(tmp))
        store.record_event("recruiter.activity", {"recruiter": "Priya", "action": "search"})
        store.record_event("voice.usage", {"utterances": 3, "state": "speaking"})

        activity = store.query_events(event_type="recruiter.activity")
        assert len(activity) == 1
        assert activity[0]["payload"]["recruiter"] == "Priya"

        summary = store.summary()
        assert summary["total_events"] == 2
        assert summary["by_type"]["recruiter.activity"] == 1


def test_score_distribution_and_semantic_stats():
    candidates = [
        {"score": 85, "semantic_score": 90, "eligible": True},
        {"score": 45, "semantic_score": 40, "eligible": False},
        {"score": 70, "semantic_score": 65, "eligible": True},
    ]
    stats = build_semantic_ranking_stats(candidates)
    assert stats["total_candidates"] == 3
    assert stats["eligible_count"] == 2
    assert stats["average_score"] == round((85 + 45 + 70) / 3, 2)
    assert len(stats["score_distribution"]) == 5  # [0-100] bins


def test_hiring_funnel():
    resume = {"applicants": 10, "parsed": 8, "matched": 6, "failed": 2}
    workflow = {"ranked": 5, "shortlisted": 4, "interviewed": 3, "offered": 2, "hired": 1}
    funnel = build_hiring_funnel(resume, workflow)
    stages = [item["stage"] for item in funnel]
    assert stages == ["applicants", "parsed", "matched", "ranked", "shortlisted", "interviewed", "offered", "hired"]
    assert funnel[0]["value"] == 10
    assert funnel[-1]["value"] == 1


def test_voice_and_mcp_usage():
    voice = [
        {"payload": {"utterances": 2, "state": "listening"}},
        {"payload": {"utterances": 5, "state": "speaking"}},
    ]
    voice_stats = build_voice_usage(voice)
    assert voice_stats["total_sessions"] == 2
    assert voice_stats["total_utterances"] == 7

    mcp = [
        {"payload": {"server": "email", "tool": "email.send", "success": True}},
        {"payload": {"server": "email", "tool": "email.send", "success": False, "used_fallback": True}},
    ]
    mcp_stats = build_mcp_usage(mcp)
    assert mcp_stats["total_calls"] == 2
    assert mcp_stats["failures"] == 1
    assert mcp_stats["fallbacks"] == 1


def test_time_to_hire():
    events = [
        {"timestamp": 100, "payload": {"started_at": 100, "completed_at": 100 + 172800, "hires": 2}},
    ]
    tth = build_time_to_hire(events)
    assert tth["average_days"] == 2.0
    assert tth["total_hires"] == 2


def test_analytics_overview_shape():
    service = AnalyticsService()  # uses real singletons (empty store is fine)
    overview = service.get_overview()

    expected_keys = [
        "hiring_funnel",
        "candidate_pipeline",
        "resume_processing",
        "ai_score_distribution",
        "semantic_ranking",
        "recruiter_activity",
        "interview_scheduling",
        "voice_ai_usage",
        "rag_query_stats",
        "mcp_tool_usage",
        "time_to_hire",
        "department_wise_hiring",
        "hiring_trends",
        "kpis",
    ]
    for key in expected_keys:
        assert key in overview, f"Missing metric group: {key}"


if __name__ == "__main__":
    tests = [
        test_event_store_roundtrip,
        test_score_distribution_and_semantic_stats,
        test_hiring_funnel,
        test_voice_and_mcp_usage,
        test_time_to_hire,
        test_analytics_overview_shape,
    ]
    for test in tests:
        try:
            test()
            print(f"PASS: {test.__name__}")
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL: {test.__name__}: {exc}")
            raise
    print("ALL ANALYTICS TESTS PASSED")
