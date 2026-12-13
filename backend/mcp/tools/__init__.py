"""MCP tool wrappers for AI agents (Phase 6).

Each tool module provides a thin, typed wrapper around `mcp_registry.call_tool`.
Agents depend on these wrappers (not on the registry directly) so the tool
contract is explicit and the resilience/fallback behavior is centralized.
"""
from __future__ import annotations

from mcp.tools.calendar_tools import (
    schedule_interviews_tool,
    list_availability_tool,
)
from mcp.tools.email_tools import send_email_tool, send_bulk_emails_tool
from mcp.tools.file_tools import (
    list_resumes_tool,
    read_resume_tool,
    read_resume_text_tool,
)
from mcp.tools.hr_database_tools import (
    query_candidates_tool,
    upsert_candidate_tool,
)
from mcp.tools.voice_tools import make_candidate_call_tool

__all__ = [
    "schedule_interviews_tool",
    "list_availability_tool",
    "send_email_tool",
    "send_bulk_emails_tool",
    "list_resumes_tool",
    "read_resume_tool",
    "read_resume_text_tool",
    "query_candidates_tool",
    "upsert_candidate_tool",
    "make_candidate_call_tool",
]
