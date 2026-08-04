"""Email MCP tool wrappers (Phase 6)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.registry import mcp_registry


def send_email_tool(
    to: List[str],
    subject: str,
    body: str,
    cc: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Send an email via the Email MCP server."""
    response = mcp_registry.call_tool(
        "email.send",
        {"to": to, "subject": subject, "body": body, "cc": cc},
    )
    return {"success": response.success, "data": response.data, "response": response.to_dict()}


def send_bulk_emails_tool(
    candidates: List[Dict[str, Any]],
    subject: str,
    body_template: str,
) -> Dict[str, Any]:
    """Send bulk interview emails to candidates via the Email MCP server."""
    # Body template may reference {name}, {date}, {time}, {link}.
    response = mcp_registry.call_tool(
        "email.send_bulk",
        {"candidates": candidates, "subject": subject, "body": body_template},
    )
    return {"success": response.success, "data": response.data, "response": response.to_dict()}
