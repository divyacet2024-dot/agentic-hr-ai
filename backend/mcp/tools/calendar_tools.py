"""Calendar MCP tool wrappers (Phase 6)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.registry import mcp_registry


def schedule_interviews_tool(
    candidates: List[Dict[str, Any]],
    interview_date: str,
    interview_start_time: str,
    interview_duration_minutes: int = 60,
    interviewers: Optional[List[str]] = None,
    max_interviews_per_interviewer: int = 5,
) -> Dict[str, Any]:
    """Schedule interviews for candidates via the Calendar MCP server."""
    response = mcp_registry.call_tool(
        "calendar.schedule_interviews",
        {
            "candidates": candidates,
            "interview_date": interview_date,
            "interview_start_time": interview_start_time,
            "interview_duration_minutes": interview_duration_minutes,
            "interviewers": interviewers,
            "max_interviews_per_interviewer": max_interviews_per_interviewer,
        },
    )
    return {"success": response.success, "data": response.data, "response": response.to_dict()}


def list_availability_tool(
    interviewers: List[str],
    interview_date: str,
) -> Dict[str, Any]:
    """List interviewer availability via the Calendar MCP server."""
    response = mcp_registry.call_tool(
        "calendar.list_availability",
        {"interviewers": interviewers, "interview_date": interview_date},
    )
    return {"success": response.success, "data": response.data, "response": response.to_dict()}
