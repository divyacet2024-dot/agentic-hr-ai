"""Protocol dataclasses for the MCP integration layer (Phase 6).

These define the structured contract shared across the MCP client, registry,
retry/timeout managers, audit logger, and fallback providers.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class MCPTool:
    """A discovered MCP tool exposed by a server."""

    server: str
    name: str
    description: str = ""
    input_schema: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "server": self.server,
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass
class MCPRequest:
    """A single tool invocation request."""

    server: str
    tool: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "server": self.server,
            "tool": self.tool,
            "request_id": self.request_id,
            "timestamp": self.timestamp,
        }


@dataclass
class MCPResponse:
    """A structured result from an MCP tool call."""

    server: str
    tool: str
    success: bool
    data: Any = None
    error: Optional[str] = None
    duration_ms: float = 0.0
    used_fallback: bool = False
    fallback_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "server": self.server,
            "tool": self.tool,
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "used_fallback": self.used_fallback,
            "fallback_reason": self.fallback_reason,
        }


@dataclass
class MCPHealth:
    """Health status of a single MCP server."""

    server: str
    status: str  # "healthy" | "unhealthy" | "unconfigured"
    latency_ms: float = 0.0
    error: Optional[str] = None
    tools: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "server": self.server,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "tools": self.tools,
        }


class MCPError(Exception):
    """Base error for the MCP layer."""

    def __init__(self, message: str, server: str = "", tool: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.server = server
        self.tool = tool


class MCPTimeoutError(MCPError):
    """Raised when a tool call exceeds the configured timeout."""


class MCPUnavailableError(MCPError):
    """Raised when an MCP server is unavailable or unconfigured."""
