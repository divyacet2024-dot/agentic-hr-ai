"""File Storage MCP tool wrappers (Phase 6)."""
from __future__ import annotations

from typing import Any, Dict

from mcp.registry import mcp_registry


def list_resumes_tool() -> Dict[str, Any]:
    """List uploaded resumes via the File Storage MCP server."""
    response = mcp_registry.call_tool("file_storage.list_resumes", {})
    return {"success": response.success, "data": response.data, "response": response.to_dict()}


def read_resume_tool(path: str) -> Dict[str, Any]:
    """Read a resume file's metadata via the File Storage MCP server."""
    response = mcp_registry.call_tool("file_storage.read_resume", {"path": path})
    return {"success": response.success, "data": response.data, "response": response.to_dict()}


def read_resume_text_tool(path: str) -> Dict[str, Any]:
    """Read a resume file's raw text via the File Storage MCP server."""
    response = mcp_registry.call_tool("file_storage.read_resume_text", {"path": path})
    return {"success": response.success, "data": response.data, "response": response.to_dict()}
