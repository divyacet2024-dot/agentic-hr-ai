"""Health checking for registered MCP servers (Phase 6).

A `ToolHealthManager` runs a health check against each registered MCP server
(with its own timeout) and returns a health snapshot. It does not call tools —
only verifies connectivity.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, Optional

from mcp.models import MCPHealth


class ToolHealthManager:
    """Performs health checks against registered MCP servers.

    Single responsibility: health checking only.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        timeout_seconds: float = 3.0,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.timeout_seconds = max(0.1, float(timeout_seconds))

    def check_server(
        self,
        server_name: str,
        base_url: str,
        health_fn: Optional[Callable[[], Dict[str, Any]]] = None,
    ) -> MCPHealth:
        """Run a single server health check.

        Args:
            server_name: The MCP server name.
            base_url: The configured base URL (empty means unconfigured).
            health_fn: Optional callable returning a health dict; if None, the
                server is treated as unconfigured (no live call).
        """
        if not base_url:
            return MCPHealth(server=server_name, status="unconfigured")

        if health_fn is None:
            return MCPHealth(server=server_name, status="unconfigured")

        start = time.time()
        try:
            result = health_fn()
            latency_ms = (time.time() - start) * 1000.0
            status = "healthy" if result.get("status") == "healthy" else "unhealthy"
            return MCPHealth(
                server=server_name,
                status=status,
                latency_ms=latency_ms,
                error=result.get("error"),
                tools=result.get("tools", []),
            )
        except Exception as exc:
            latency_ms = (time.time() - start) * 1000.0
            self.logger.warning("Health check failed for %s: %s", server_name, exc)
            return MCPHealth(
                server=server_name,
                status="unhealthy",
                latency_ms=latency_ms,
                error=str(exc),
            )

    def check_all(
        self,
        servers: Dict[str, str],
        health_fns: Optional[Dict[str, Callable[[], Dict[str, Any]]]] = None,
    ) -> List[MCPHealth]:
        """Run health checks across all configured servers.

        Args:
            servers: Mapping of server name -> base URL.
            health_fns: Optional mapping of server name -> health callable.
        """
        health_fns = health_fns or {}
        results: List[MCPHealth] = []
        for server_name, base_url in servers.items():
            results.append(
                self.check_server(server_name, base_url, health_fns.get(server_name))
            )
        return results

    def to_dicts(self, results: List[MCPHealth]) -> List[Dict[str, Any]]:
        """Convert health results to serializable dicts."""
        return [h.to_dict() for h in results]
