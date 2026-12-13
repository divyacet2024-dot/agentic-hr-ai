"""Central configuration for the Enterprise MCP Integration layer (Phase 6).

All MCP server endpoints, timeouts, retry counts, and fallback flags live here
so they can be tuned from a single file without touching the transport or
agent logic.
"""
from __future__ import annotations

import os
from typing import Any, Dict


class MCPConfig:
    """Configuration singleton for the MCP integration layer."""

    def __init__(self) -> None:
        # Global default timeout (seconds) for any single MCP tool call.
        self.default_timeout_seconds: float = float(
            os.getenv("MCP_DEFAULT_TIMEOUT_SECONDS", "10")
        )

        # Default number of attempts for RetryManager (1 = no retry).
        self.default_retries: int = int(os.getenv("MCP_DEFAULT_RETRIES", "3"))

        # Base backoff (seconds) for exponential backoff between retries.
        self.retry_base_backoff_seconds: float = float(
            os.getenv("MCP_RETRY_BASE_BACKOFF_SECONDS", "0.5")
        )

        # Health check timeout (seconds) per server.
        self.health_timeout_seconds: float = float(
            os.getenv("MCP_HEALTH_TIMEOUT_SECONDS", "3")
        )

        # When true, fall back to local providers when an MCP server is down.
        self.enable_fallback: bool = (
            os.getenv("ENABLE_MCP_FALLBACK", "true").lower() == "true"
        )

        # When true, every MCP request/response is logged via AuditLogger.
        self.enable_mcp_logging: bool = (
            os.getenv("ENABLE_MCP_LOGGING", "true").lower() == "true"
        )

        # Registered MCP servers (name -> base URL). When a server base URL is
        # empty, the registry falls back to local providers for that server.
        self.servers: Dict[str, str] = {
            "calendar": os.getenv("MCP_CALENDAR_SERVER_URL", ""),
            "email": os.getenv("MCP_EMAIL_SERVER_URL", ""),
            "file_storage": os.getenv("MCP_FILE_STORAGE_SERVER_URL", ""),
            "hr_database": os.getenv("MCP_HR_DATABASE_SERVER_URL", ""),
            "voice": os.getenv("MCP_VOICE_SERVER_URL", ""),
        }

    def server_url(self, server_name: str) -> str:
        """Return the configured base URL for a server (may be empty)."""
        return self.servers.get(server_name, "")

    def server_configured(self, server_name: str) -> bool:
        """Return True when a server has a configured base URL."""
        return bool(self.server_url(server_name).strip())

    def to_dict(self) -> Dict[str, Any]:
        """Return a serializable snapshot for logging/diagnostics."""
        return {
            "default_timeout_seconds": self.default_timeout_seconds,
            "default_retries": self.default_retries,
            "retry_base_backoff_seconds": self.retry_base_backoff_seconds,
            "health_timeout_seconds": self.health_timeout_seconds,
            "enable_fallback": self.enable_fallback,
            "enable_mcp_logging": self.enable_mcp_logging,
            "servers": {name: (url or "") for name, url in self.servers.items()},
        }


# Module-level singleton so the whole app shares one MCP configuration.
mcp_config = MCPConfig()
