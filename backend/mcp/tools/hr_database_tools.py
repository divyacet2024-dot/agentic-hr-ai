"""HR Database MCP tool wrappers (Phase 6)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.registry import mcp_registry


def query_candidates_tool(filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Query candidates in the HR Database MCP server."""
    response = mcp_registry.call_tool("hr_database.query_candidates", {"filters": filters or {}})
    return {"success": response.success, "data": response.data, "response": response.to_dict()}


def upsert_candidate_tool(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """Upsert a candidate in the HR Database MCP server."""
    response = mcp_registry.call_tool("hr_database.upsert_candidate", {"candidate": candidate})
    return {"success": response.success, "data": response.data, "response": response.to_dict()}
