"""MetricsAggregator for the Enterprise Analytics Dashboard (Phase 8).

Pure aggregation logic: given raw data reads from the reusable services
(WorkflowManager, SemanticRankingService, RAGService, MCPRegistry, EventStore),
this module computes the analytical metrics (funnel, distribution, trends,
KPIs, department-wise, time-to-hire).

Single responsibility (SOLID): aggregation ONLY. It performs no I/O and has no
knowledge of the persistence layer or HTTP. It operates on plain dicts/lists.
"""
from __future__ import annotations

import statistics
from typing import Any, Dict, List, Optional

# -------------------------------------------------------------------------- #
# Funnel helpers                                                              #
# -------------------------------------------------------------------------- #

FUNNEL_STAGES = [
    "applicants",
    "parsed",
    "matched",
    "ranked",
    "shortlisted",
    "interviewed",
    "offered",
    "hired",
]


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def build_hiring_funnel(resume_stats: Dict[str, Any], workflow_stats: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build the hiring funnel stages from raw resume + workflow stats.

    Args:
        resume_stats: dict with applicants, parsed, failed, matched counts.
        workflow_stats: dict with ranked, shortlisted, interviewed, offered, hired.

    Returns:
        A list of {stage, value} dicts in funnel order.
    """
    return [
        {"stage": "applicants", "value": _safe_int(resume_stats.get("applicants"))},
        {"stage": "parsed", "value": _safe_int(resume_stats.get("parsed"))},
        {"stage": "matched", "value": _safe_int(resume_stats.get("matched"))},
        {"stage": "ranked", "value": _safe_int(workflow_stats.get("ranked"))},
        {"stage": "shortlisted", "value": _safe_int(workflow_stats.get("shortlisted"))},
        {"stage": "interviewed", "value": _safe_int(workflow_stats.get("interviewed"))},
        {"stage": "offered", "value": _safe_int(workflow_stats.get("offered"))},
        {"stage": "hired", "value": _safe_int(workflow_stats.get("hired"))},
    ]


def build_candidate_pipeline(workflow_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build candidate pipeline buckets from workflow completion events.

    Classifies each workflow event into a pipeline stage (role, status).

    Args:
        workflow_events: list of workflow.completed event dicts.

    Returns:
        A list of {role, status, count} grouped rows.
    """
    buckets: Dict[tuple, int] = {}
    for event in workflow_events:
        payload = event.get("payload") or {}
        role = payload.get("role") or "General"
        status = payload.get("status") or "completed"
        key = (role, status)
        buckets[key] = buckets.get(key, 0) + 1

    return [
        {"role": role, "status": status, "count": count}
        for (role, status), count in sorted(buckets.items())
    ]


# -------------------------------------------------------------------------- #
# Score distribution                                                          #
# -------------------------------------------------------------------------- #

import math  # noqa: E402


def build_score_distribution(
    scores: List[float],
    bins: Optional[List[int]] = None,
) -> List[Dict[str, Any]]:
    """Build a histogram of AI/semantic scores.

    Args:
        scores: A list of numeric scores (0-100).
        bins: Optional bin edges (defaults to [0,20,40,60,80,100]).

    Returns:
        A list of {bucket, range, count} dicts.
    """
    edges = bins or [0, 20, 40, 60, 80, 100]
    result: List[Dict[str, Any]] = []
    for i in range(len(edges) - 1):
        low, high = edges[i], edges[i + 1]
        count = sum(
            1 for s in scores if _safe_float(s) >= low and _safe_float(s) < high
        )
        result.append({"bucket": f"{low}-{high}", "low": low, "high": high, "count": count})
    return result


def build_semantic_ranking_stats(ranked_candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute semantic ranking summary statistics from ranked candidates.

    Args:
        ranked_candidates: list of candidate dicts with `score`, `semantic_score`,
            and `eligible`.

    Returns:
        A dict with average_score, average_semantic, eligible_count, total, and
        a per-bucket distribution.
    """
    scores = [_safe_float(c.get("score")) for c in ranked_candidates]
    semantic_scores = [_safe_float(c.get("semantic_score")) for c in ranked_candidates]
    eligible = sum(1 for c in ranked_candidates if c.get("eligible"))

    return {
        "total_candidates": len(ranked_candidates),
        "eligible_count": eligible,
        "average_score": round(statistics.mean(scores), 2) if scores else 0.0,
        "average_semantic_score": round(statistics.mean(semantic_scores), 2) if semantic_scores else 0.0,
        "score_distribution": build_score_distribution(scores),
    }


# -------------------------------------------------------------------------- #
# Recruiter activity / voice usage                                            #
# -------------------------------------------------------------------------- #

def build_recruiter_activity(activity_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate recruiter activity by recruiter and action type.

    Args:
        activity_events: list of recruiter.activity event dicts.

    Returns:
        A list of {recruiter, action, count} rows.
    """
    buckets: Dict[tuple, int] = {}
    for event in activity_events:
        payload = event.get("payload") or {}
        recruiter = payload.get("recruiter") or "Unknown"
        action = payload.get("action") or "viewed"
        key = (recruiter, action)
        buckets[key] = buckets.get(key, 0) + 1
    return [
        {"recruiter": recruiter, "action": action, "count": count}
        for (recruiter, action), count in sorted(buckets.items())
    ]


def build_voice_usage(voice_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate Voice AI usage from voice.usage events.

    Args:
        voice_events: list of voice.usage event dicts.

    Returns:
        A dict with total_sessions, total_utterances, and per-state counts.
    """
    total_sessions = len(voice_events)
    total_utterances = 0
    state_counts: Dict[str, int] = {}
    for event in voice_events:
        payload = event.get("payload") or {}
        total_utterances += _safe_int(payload.get("utterances"))
        state = payload.get("state") or "idle"
        state_counts[state] = state_counts.get(state, 0) + 1
    return {
        "total_sessions": total_sessions,
        "total_utterances": total_utterances,
        "state_counts": state_counts,
    }


# -------------------------------------------------------------------------- #
# Interview scheduling                                                        #
# -------------------------------------------------------------------------- #

def build_interview_stats(scheduling_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate interview scheduling statistics.

    Args:
        scheduling_events: list of interview.scheduled event dicts.

    Returns:
        A dict with total_scheduled, scheduled_by_mode, and per-role counts.
    """
    total = len(scheduling_events)
    by_mode: Dict[str, int] = {}
    by_role: Dict[str, int] = {}
    for event in scheduling_events:
        payload = event.get("payload") or {}
        mode = payload.get("mode") or "video"
        role = payload.get("role") or "General"
        by_mode[mode] = by_mode.get(mode, 0) + 1
        by_role[role] = by_role.get(role, 0) + 1
    return {
        "total_scheduled": total,
        "scheduled_by_mode": by_mode,
        "scheduled_by_role": by_role,
    }


# -------------------------------------------------------------------------- #
# RAG + MCP usage                                                             #
# -------------------------------------------------------------------------- #

def build_rag_stats(rag_events: List[Dict[str, Any]], kb_stats: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate RAG query + knowledge base statistics.

    Args:
        rag_events: list of rag.query event dicts.
        kb_stats: list of knowledge base stat dicts (slug, label, documents, chunks).

    Returns:
        A dict with total_queries, queries_by_kb, and knowledge_bases.
    """
    total_queries = len(rag_events)
    by_kb: Dict[str, int] = {}
    for event in rag_events:
        payload = event.get("payload") or {}
        kb = payload.get("knowledge_base") or "unknown"
        by_kb[kb] = by_kb.get(kb, 0) + 1
    return {
        "total_queries": total_queries,
        "queries_by_kb": by_kb,
        "knowledge_bases": kb_stats,
    }


def build_mcp_usage(mcp_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate MCP tool usage.

    Args:
        mcp_events: list of mcp.tool event dicts.

    Returns:
        A dict with total_calls, by_server, by_tool, failures, fallbacks.
    """
    total = len(mcp_events)
    by_server: Dict[str, int] = {}
    by_tool: Dict[str, int] = {}
    failures = 0
    fallbacks = 0
    for event in mcp_events:
        payload = event.get("payload") or {}
        server = payload.get("server") or "unknown"
        tool = payload.get("tool") or "unknown"
        by_server[server] = by_server.get(server, 0) + 1
        by_tool[tool] = by_tool.get(tool, 0) + 1
        if payload.get("success") is False:
            failures += 1
        if payload.get("used_fallback"):
            fallbacks += 1
    return {
        "total_calls": total,
        "by_server": by_server,
        "by_tool": by_tool,
        "failures": failures,
        "fallbacks": fallbacks,
    }


# -------------------------------------------------------------------------- #
# Time-to-hire + trends + departments                                         #
# -------------------------------------------------------------------------- #

def build_time_to_hire(workflow_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute the average time-to-hire (days) from workflow completion events.

    Args:
        workflow_events: list of workflow.completed events with `started_at`,
            `completed_at`, and `hires`.

    Returns:
        A dict with average_days, total_completed, and total_hires.
    """
    total_completed = len(workflow_events)
    total_hires = 0
    durations: List[float] = []
    for event in workflow_events:
        payload = event.get("payload") or {}
        total_hires += _safe_int(payload.get("hires"))
        started = _safe_float(payload.get("started_at"))
        completed = _safe_float(payload.get("completed_at"))
        if started and completed and completed >= started:
            durations.append((completed - started) / 86400.0)
    average = round(statistics.mean(durations), 1) if durations else 0.0
    return {
        "average_days": average,
        "total_completed": total_completed,
        "total_hires": total_hires,
    }


def build_department_stats(department_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate department-wise hiring.

    Args:
        department_events: list of workflow.completed events with `department`.

    Returns:
        A list of {department, openings, hires} rows.
    """
    buckets: Dict[str, Dict[str, int]] = {}
    for event in department_events:
        payload = event.get("payload") or {}
        dept = payload.get("department") or "General"
        entry = buckets.setdefault(dept, {"openings": 0, "hires": 0})
        entry["openings"] += _safe_int(payload.get("openings"))
        entry["hires"] += _safe_int(payload.get("hires"))
    return [
        {"department": dept, "openings": stats["openings"], "hires": stats["hires"]}
        for dept, stats in sorted(buckets.items())
    ]


def build_hiring_trends(workflow_events: List[Dict[str, Any]], bins: int = 12) -> List[Dict[str, Any]]:
    """Build a time-series of hiring completions.

    Args:
        workflow_events: list of workflow.completed events with a `period` or
            `completed_at` timestamp.
        bins: Number of time buckets to produce (default 12).

    Returns:
        A list of {period, label, hires, openings} buckets (most recent last).
    """
    # If events carry an explicit `period` label, use it directly.
    explicit = [e.get("payload", {}).get("period") for e in workflow_events if e.get("payload", {}).get("period")]
    if explicit:
        buckets: Dict[str, Dict[str, int]] = {}
        for event in workflow_events:
            payload = event.get("payload") or {}
            period = payload.get("period") or "unknown"
            entry = buckets.setdefault(period, {"hires": 0, "openings": 0})
            entry["hires"] += _safe_int(payload.get("hires"))
            entry["openings"] += _safe_int(payload.get("openings"))
        return [
            {"period": period, "label": period, "hires": stats["hires"], "openings": stats["openings"]}
            for period, stats in sorted(buckets.items())
        ]

    # Fallback: bucket by hour-of-timestamp into `bins` slots.
    counts: List[Dict[str, Any]] = []
    for i in range(bins):
        counts.append({"period": i, "label": f"Slot {i + 1}", "hires": 0, "openings": 0})
    if not workflow_events:
        return counts

    # Sort by timestamp to spread into buckets.
    timestamps = sorted(_safe_float(e.get("timestamp")) for e in workflow_events)
    lo, hi = timestamps[0], timestamps[-1]
    span = (hi - lo) or 1.0
    for event in workflow_events:
        ts = _safe_float(event.get("timestamp"))
        idx = min(int(((ts - lo) / span) * bins), bins - 1)
        payload = event.get("payload") or {}
        counts[idx]["hires"] += _safe_int(payload.get("hires"))
        counts[idx]["openings"] += _safe_int(payload.get("openings"))
    return counts
