"""MCP Integration API endpoints (Phase 6).

Exposes a thin, read-oriented surface for the MCP layer:
  - GET  /api/mcp/health  : server health + discovered tools + audit summary
  - GET  /api/mcp/tools   : list discovered tools
  - POST /api/mcp/call    : invoke a tool by name (used by agents/diagnostics)

These endpoints do NOT change any existing API contract; they are additive.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from mcp.registry import mcp_registry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/mcp", tags=["MCP Integration"])


@router.get("/health")
async def mcp_health():
    """Return MCP server health, discovered tools, and audit summary."""
    try:
        return mcp_registry.health()
    except Exception as exc:
        logger.exception("MCP health check failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": str(exc)},
        )


@router.get("/tools")
async def mcp_tools():
    """Return the discovered tool catalog."""
    try:
        return {"status": "success", "tools": mcp_registry.list_tools()}
    except Exception as exc:
        logger.exception("MCP tools listing failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": str(exc)},
        )


@router.post("/call")
async def mcp_call(request: Dict[str, Any]):
    """Invoke an MCP tool by name.

    Accepts:
    - tool: The tool name (e.g. "calendar.schedule_interviews").
    - arguments: The tool arguments dict (optional).
    """
    try:
        tool = request.get("tool", "")
        arguments = request.get("arguments", {})
        if not tool:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "Tool name is required."},
            )
        response = mcp_registry.call_tool(tool, arguments)
        return {
            "status": "success" if response.success else "error",
            "tool": tool,
            "response": response.to_dict(),
        }
    except Exception as exc:
        logger.exception("MCP tool call failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": str(exc)},
        )
