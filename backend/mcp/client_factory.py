"""Factory for composing the MCP client with resilience policies (Phase 6).

Given a raw transport, wraps it with TimeoutManager -> RetryManager so the
returned callable enforces timeouts and automatic retries. The audit logger and
fallback manager are wired at the registry layer (which owns the full lifecycle).
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

from mcp.client import HttpMCPClient, MCPClient
from mcp.config import mcp_config
from mcp.retry_manager import RetryManager
from mcp.timeout_manager import TimeoutManager


def build_mcp_client(
    server_name: str,
    base_url: str,
    logger: Optional[logging.Logger] = None,
    timeout_seconds: Optional[float] = None,
    max_retries: Optional[int] = None,
) -> Optional[MCPClient]:
    """Build a raw MCP client for a configured server.

    Returns None when the server has no configured base URL (so the caller can
    use the fallback provider instead).
    """
    if not base_url or not base_url.strip():
        return None

    timeout = timeout_seconds if timeout_seconds is not None else mcp_config.default_timeout_seconds
    return HttpMCPClient(
        server_name=server_name,
        base_url=base_url,
        logger=logger,
        timeout=timeout,
    )


def build_protected_call(
    client: MCPClient,
    logger: Optional[logging.Logger] = None,
    timeout_seconds: Optional[float] = None,
    max_retries: Optional[int] = None,
) -> Callable[[str, Dict[str, Any]], Any]:
    """Wrap a raw client's `call_tool` with timeout + retry enforcement.

    Returns a callable `(tool_name, arguments) -> result` that raises
    MCPError subclasses on failure after retries/timeout.
    """
    timeout = timeout_seconds if timeout_seconds is not None else mcp_config.default_timeout_seconds
    retries = max_retries if max_retries is not None else mcp_config.default_retries

    timeout_mgr = TimeoutManager(
        call_fn=client.call_tool,
        server=client.server_name,
        timeout_seconds=timeout,
    )
    retry_mgr = RetryManager(
        call_fn=timeout_mgr.call,
        logger=logger,
        max_attempts=retries,
        base_backoff_seconds=mcp_config.retry_base_backoff_seconds,
    )
    return retry_mgr.call
