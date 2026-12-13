"""Enterprise MCP Integration layer (Phase 6).

Provides a single, reusable MCP client that all AI agents use to invoke
external enterprise tools (Calendar, Email, File Storage, HR Database)
instead of calling external services directly.

Public exports:
  - MCPClient / HttpMCPClient     : transport abstraction
  - MCPRegistry / mcp_registry    : tool discovery + routing
  - build_mcp_client              : factory composing client with policies
  - ToolHealthManager             : health checks
  - AuditLogger                   : structured MCP request logging
  - MCPTool / MCPRequest / MCPResponse / MCPHealth : protocol dataclasses
  - MCPConfig / mcp_config        : configuration singleton
"""
from __future__ import annotations

from mcp.audit_logger import AuditLogger, audit_logger
from mcp.client import MCPClient, HttpMCPClient
from mcp.client_factory import build_mcp_client
from mcp.config import MCPConfig, mcp_config
from mcp.health_manager import ToolHealthManager
from mcp.models import (
    MCPError,
    MCPHealth,
    MCPRequest,
    MCPResponse,
    MCPTimeoutError,
    MCPTool,
    MCPUnavailableError,
)
from mcp.registry import MCPRegistry, mcp_registry

__all__ = [
    "MCPClient",
    "HttpMCPClient",
    "MCPRegistry",
    "mcp_registry",
    "build_mcp_client",
    "ToolHealthManager",
    "AuditLogger",
    "audit_logger",
    "MCPConfig",
    "mcp_config",
    "MCPTool",
    "MCPRequest",
    "MCPResponse",
    "MCPHealth",
    "MCPError",
    "MCPTimeoutError",
    "MCPUnavailableError",
]
