"""MCP transport abstraction for the Enterprise MCP layer (Phase 6).

Defines the `MCPClient` ABC (single responsibility: transport) and a concrete
`HttpMCPClient` that talks to a JSON-RPC over HTTP server. The ABC exposes a
narrow interface (connect / disconnect / list_tools / call_tool / health_check)
so agents and the registry depend on the abstraction, not on transport details.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from mcp.models import MCPTool, MCPUnavailableError


class MCPClient(ABC):
    """Abstract transport for communicating with an MCP server."""

    def __init__(self, server_name: str, base_url: str, logger: Optional[logging.Logger] = None) -> None:
        self.server_name = server_name
        self.base_url = base_url.rstrip("/")
        self.logger = logger or logging.getLogger(__name__)

    @abstractmethod
    def connect(self) -> None:
        """Establish a connection to the MCP server (no-op for stateless HTTP)."""

    @abstractmethod
    def disconnect(self) -> None:
        """Tear down the connection (no-op for stateless HTTP)."""

    @abstractmethod
    def list_tools(self) -> List[MCPTool]:
        """Discover tools exposed by the MCP server."""

    @abstractmethod
    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Invoke a tool and return its raw result."""

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Return a basic health dict for the server."""


class HttpMCPClient(MCPClient):
    """JSON-RPC over HTTP transport for an MCP server.

    Uses the standard library `urllib.request` so no extra dependency is
    required. Method calls are synchronous for simplicity; the timeout and
    retry policies wrap this client at a higher layer.
    """

    def __init__(self, server_name: str, base_url: str, logger: Optional[logging.Logger] = None, timeout: float = 10.0) -> None:
        super().__init__(server_name, base_url, logger)
        self.timeout = timeout

    def connect(self) -> None:
        # Stateless HTTP: nothing to do.
        return None

    def disconnect(self) -> None:
        # Stateless HTTP: nothing to do.
        return None

    def _post(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Perform a JSON-RPC POST request."""
        import urllib.error
        import urllib.request

        payload = {
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex,
            "method": method,
            "params": params,
        }
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.base_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                data = json.loads(raw)
        except urllib.error.HTTPError as exc:
            raise MCPUnavailableError(
                f"HTTP error {exc.code} from MCP server {self.server_name}",
                server=self.server_name,
            ) from exc
        except urllib.error.URLError as exc:
            raise MCPUnavailableError(
                f"Unable to reach MCP server {self.server_name}: {exc.reason}",
                server=self.server_name,
            ) from exc
        except Exception as exc:
            raise MCPUnavailableError(
                f"MCP request to {self.server_name} failed: {exc}",
                server=self.server_name,
            ) from exc

        if "error" in data and data.get("error"):
            err = data["error"]
            raise MCPUnavailableError(
                f"MCP server error: {err.get('message', err)}",
                server=self.server_name,
            )
        if "result" not in data:
            raise MCPUnavailableError(
                f"MCP server returned no result for {method}",
                server=self.server_name,
            )
        return data["result"]

    def list_tools(self) -> List[MCPTool]:
        result = self._post("tools/list", {})
        tools = result.get("tools", []) if isinstance(result, dict) else []
        parsed: List[MCPTool] = []
        for item in tools:
            if not isinstance(item, dict):
                continue
            parsed.append(
                MCPTool(
                    server=self.server_name,
                    name=item.get("name", ""),
                    description=item.get("description", ""),
                    input_schema=item.get("inputSchema", {}),
                )
            )
        return parsed

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        result = self._post(
            "tools/call",
            {"name": tool_name, "arguments": arguments or {}},
        )
        if isinstance(result, dict) and "content" in result:
            return result["content"]
        return result

    def health_check(self) -> Dict[str, Any]:
        start = time.time()
        try:
            result = self._post("health", {})
            latency_ms = (time.time() - start) * 1000.0
            return {"status": "healthy", "latency_ms": latency_ms, "result": result}
        except Exception as exc:
            latency_ms = (time.time() - start) * 1000.0
            return {"status": "unhealthy", "latency_ms": latency_ms, "error": str(exc)}
