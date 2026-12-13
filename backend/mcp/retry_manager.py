"""Automatic retry policy for MCP tool calls (Phase 6).

Wraps the raw MCP client's `call_tool` with retryable attempt handling and
exponential backoff. Only retries errors classified as retryable (transient
unavailability / timeouts) — never silent-success or non-retryable errors.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, Optional

from mcp.models import MCPError, MCPTimeoutError, MCPUnavailableError


class RetryManager:
    """Adds configurable retry-with-backoff to a raw call function.

    Single responsibility: retry orchestration only.
    """

    def __init__(
        self,
        call_fn: Callable[[str, Dict[str, Any]], Any],
        logger: Optional[logging.Logger] = None,
        max_attempts: int = 3,
        base_backoff_seconds: float = 0.5,
    ) -> None:
        self.call_fn = call_fn
        self.logger = logger or logging.getLogger(__name__)
        self.max_attempts = max(1, int(max_attempts))
        self.base_backoff_seconds = max(0.0, float(base_backoff_seconds))

    def call(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Invoke the underlying call with retry + exponential backoff."""
        last_error: Optional[Exception] = None

        for attempt in range(1, self.max_attempts + 1):
            try:
                return self.call_fn(tool_name, arguments)
            except (MCPTimeoutError, MCPUnavailableError) as exc:
                last_error = exc
                if attempt >= self.max_attempts:
                    self.logger.warning(
                        "MCP call %s failed after %s attempts: %s",
                        tool_name,
                        attempt,
                        exc.message,
                    )
                    break
                backoff = self.base_backoff_seconds * (2 ** (attempt - 1))
                self.logger.info(
                    "MCP call %s retryable failure (attempt %s/%s); retrying in %.2fs",
                    tool_name,
                    attempt,
                    self.max_attempts,
                    backoff,
                )
                time.sleep(backoff)
            except MCPError as exc:
                # Non-retryable MCP error — surface immediately.
                raise exc
            except Exception as exc:  # pragma: no cover - defensive
                last_error = exc
                if attempt >= self.max_attempts:
                    break
                backoff = self.base_backoff_seconds * (2 ** (attempt - 1))
                time.sleep(backoff)

        if isinstance(last_error, MCPError):
            raise last_error
        raise MCPError(f"MCP call {tool_name} failed after {self.max_attempts} attempts", tool=tool_name)
