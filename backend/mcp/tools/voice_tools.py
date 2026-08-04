"""Voice MCP tool wrappers (Phase 6)."""
from __future__ import annotations

from typing import Any, Dict

from mcp.registry import mcp_registry


def make_candidate_call_tool(
    phone_number: str,
    candidate_name: str,
    job_title: str,
    interview_date: str,
) -> Dict[str, Any]:
    """Trigger a shortlist-notification voice call via the Voice MCP server."""
    response = mcp_registry.call_tool(
        "voice.make_candidate_call",
        {
            "phone_number": phone_number,
            "candidate_name": candidate_name,
            "job_title": job_title,
            "interview_date": interview_date,
        },
    )
    return {"success": response.success, "data": response.data, "response": response.to_dict()}
