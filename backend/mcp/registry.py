"""MCPRegistry: tool discovery, catalog, and routing (Phase 6).

The registry owns the full tool lifecycle:
  - Discovers tools from configured MCP servers (via `MCPClient.list_tools`).
  - Maintains a catalog of discovered + local fallback tool names.
  - Routes `call_tool(name, args)` through the composed client (timeout + retry).
  - On server unavailability/unconfiguration, delegates to the FallbackManager.
  - Logs every request/response via the AuditLogger.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from mcp.audit_logger import AuditLogger, audit_logger
from mcp.client import MCPClient
from mcp.client_factory import build_mcp_client, build_protected_call
from mcp.config import mcp_config
from mcp.fallback import FallbackManager
from mcp.health_manager import ToolHealthManager
from mcp.models import (
    MCPError,
    MCPHealth,
    MCPRequest,
    MCPResponse,
    MCPTool,
    MCPUnavailableError,
)


class MCPRegistry:
    """Single registry that all AI agents use to invoke external tools.

    Single responsibility: discover, catalog, and route tool invocations.
    Resilience (timeout/retry/fallback/logging) is composed in but owned by
    dedicated collaborators.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        config=None,
        audit: Optional[AuditLogger] = None,
        fallback: Optional[FallbackManager] = None,
        health_manager: Optional[ToolHealthManager] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.config = config or mcp_config
        self.audit = audit or audit_logger
        self.fallback = fallback or FallbackManager(logger=self.logger)
        self.health_manager = health_manager or ToolHealthManager(
            logger=self.logger,
            timeout_seconds=self.config.health_timeout_seconds,
        )

        # server_name -> composed client (None when unconfigured).
        self._clients: Dict[str, Optional[MCPClient]] = {}
        # tool name -> server_name.
        self._tool_map: Dict[str, str] = {}
        # server_name -> health callable.
        self._health_fns: Dict[str, Callable[[], Dict[str, Any]]] = {}
        # discovered MCPTool objects.
        self._catalog: Dict[str, MCPTool] = {}

        self._init_clients()

    def _init_clients(self) -> None:
        for server_name, base_url in self.config.servers.items():
            client = build_mcp_client(server_name, base_url, logger=self.logger)
            self._clients[server_name] = client
            if client:
                self._health_fns[server_name] = client.health_check

    # ------------------------------------------------------------------ #
    # Discovery
    # ------------------------------------------------------------------ #

    def discover_tools(self) -> Dict[str, MCPTool]:
        """Discover tools from all configured servers and build the catalog.

        For unconfigured servers, registers the known local fallback tool
        names so agents can still call them (they will route to fallback).
        """
        self._catalog = {}
        local_tools = {
            "calendar": [
                "calendar.schedule_interviews",
                "calendar.list_availability",
            ],
            "email": [
                "email.send",
                "email.send_bulk",
            ],
            "file_storage": [
                "file_storage.list_resumes",
                "file_storage.read_resume",
            ],
            "hr_database": [
                "hr_database.query_candidates",
                "hr_database.upsert_candidate",
            ],
            "voice": [
                "voice.make_candidate_call",
            ],
        }

        for server_name, client in self._clients.items():
            if client is None:
                # Unconfigured server: catalog known local fallback tools.
                for tool_name in local_tools.get(server_name, []):
                    self._catalog[tool_name] = MCPTool(
                        server=server_name,
                        name=tool_name,
                        description=f"Local fallback tool for {server_name}",
                    )
                    self._tool_map[tool_name] = server_name
                continue

            try:
                discovered = client.list_tools()
                for tool in discovered:
                    self._catalog[tool.name] = tool
                    self._tool_map[tool.name] = server_name
            except MCPError as exc:
                self.logger.warning("Failed to discover tools from %s: %s", server_name, exc)
                # Register fallback tool names so the server is still usable.
                for tool_name in local_tools.get(server_name, []):
                    self._catalog[tool_name] = MCPTool(
                        server=server_name,
                        name=tool_name,
                        description=f"Fallback tool for {server_name} (discovery failed)",
                    )
                    self._tool_map[tool_name] = server_name

        return dict(self._catalog)

    def list_tools(self) -> List[Dict[str, Any]]:
        """Return the tool catalog as serializable dicts."""
        return [tool.to_dict() for tool in self._catalog.values()]

    def get_tool(self, tool_name: str) -> Optional[MCPTool]:
        return self._catalog.get(tool_name)

    # ------------------------------------------------------------------ #
    # Routing
    # ------------------------------------------------------------------ #

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> MCPResponse:
        """Invoke a tool through the composed client with resilience + logging.

        Returns an `MCPResponse` (never raises for expected failures). When the
        server is unavailable/unconfigured, delegates to the local fallback.
        """
        server = self._tool_map.get(tool_name)
        if not server:
            # Unknown tool: try a best-effort match by server prefix.
            server = tool_name.split(".")[0] if "." in tool_name else ""
        if not server or server not in self._clients:
            return self._fallback_response(tool_name, arguments, f"Unknown MCP tool {tool_name}")

        client = self._clients.get(server)
        request = MCPRequest(
            server=server,
            tool=tool_name,
            arguments=arguments,
            request_id=uuid.uuid4().hex,
        )
        self.audit.log_request(server, tool_name, arguments, request_id=request.request_id)
        start = time.time()

        # Reset audit logger enabled state on each call (cheap, keeps config live).
        self.audit.enabled = self.config.enable_mcp_logging

        if client is None:
            return self._fallback_response(tool_name, arguments, f"MCP server {server} is not configured")

        protected_call = build_protected_call(client, logger=self.logger)
        try:
            result = protected_call(tool_name, arguments)
            duration_ms = (time.time() - start) * 1000.0
            response = MCPResponse(
                server=server,
                tool=tool_name,
                success=True,
                data=result,
                duration_ms=duration_ms,
            )
        except MCPError as exc:
            duration_ms = (time.time() - start) * 1000.0
            self.audit.log_response(
                server, tool_name, request.request_id, False, duration_ms, error=exc.message
            )
            if self.config.enable_fallback:
                return self._fallback_response(
                    tool_name, arguments, f"{server} unavailable: {exc.message}"
                )
            return MCPResponse(
                server=server,
                tool=tool_name,
                success=False,
                error=exc.message,
                duration_ms=duration_ms,
            )
        except Exception as exc:  # pragma: no cover - defensive
            duration_ms = (time.time() - start) * 1000.0
            if self.config.enable_fallback:
                return self._fallback_response(
                    tool_name, arguments, f"{server} error: {exc}"
                )
            return MCPResponse(
                server=server,
                tool=tool_name,
                success=False,
                error=str(exc),
                duration_ms=duration_ms,
            )

        self.audit.log_response(
            server, tool_name, request.request_id, True, duration_ms
        )
        return response

    def _fallback_response(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        reason: str,
    ) -> MCPResponse:
        server = tool_name.split(".")[0] if "." in tool_name else tool_name
        self.logger.info("Using fallback for MCP tool %s (%s)", tool_name, reason)
        data = self.fallback.call(server, tool_name, arguments)
        return MCPResponse(
            server=server,
            tool=tool_name,
            success=True,
            data=data,
            used_fallback=True,
            fallback_reason=reason,
        )

    def health(self) -> Dict[str, Any]:
        """Run health checks across all registered servers."""
        servers = self.config.servers
        results = self.health_manager.check_all(servers, self._health_fns)
        return {
            "status": "healthy" if all(h.status == "healthy" for h in results) else "degraded",
            "servers": self.health_manager.to_dicts(results),
            "tools": self.list_tools(),
            "audit": self.audit.summary(),
        }


# Module-level singleton so the whole app shares one registry.
mcp_registry = MCPRegistry()
