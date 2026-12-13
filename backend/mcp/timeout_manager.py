"""Timeout enforcement for MCP tool calls (Phase 6).

Wraps the raw call in a configurable timeout. If the call exceeds the timeout,
an `MCPTimeoutError` is raised. This works for both synchronous (thread-pool)
and asynchronous (asyncio.wait_for) call paths.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Callable, Dict, Optional

from mcp.models import MCPTimeoutError


def _call_with_sync_timeout(
    call_fn: Callable[[str, Dict[str, Any]], Any],
    tool_name: str,
    arguments: Dict[str, Any],
    timeout_seconds: float,
    server: str,
) -> Any:
    """Run a synchronous call in a daemon thread and enforce a timeout."""
    result_box: list = []
    error_box: list = []

    def runner() -> None:
        try:
            result_box.append(call_fn(tool_name, arguments))
        except Exception as exc:  # pragma: no cover - thread boundary
            error_box.append(exc)

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    thread.join(timeout_seconds)

    if thread.is_alive():
        raise MCPTimeoutError(
            f"MCP call {tool_name} timed out after {timeout_seconds}s",
            server=server,
            tool=tool_name,
        )
    if error_box:
        raise error_box[0]
    if result_box:
        return result_box[0]
    raise MCPTimeoutError(
        f"MCP call {tool_name} produced no result",
        server=server,
        tool=tool_name,
    )


class TimeoutManager:
    """Adds a per-call timeout to a raw MCP call function.

    Single responsibility: timeout enforcement only.
    """

    def __init__(
        self,
        call_fn: Callable[[str, Dict[str, Any]], Any],
        server: str,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.call_fn = call_fn
        self.server = server
        self.timeout_seconds = max(0.1, float(timeout_seconds))

    def call(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Invoke the underlying call with a hard timeout."""
        try:
            return _call_with_sync_timeout(
                self.call_fn,
                tool_name,
                arguments,
                self.timeout_seconds,
                self.server,
            )
        except MCPTimeoutError:
            raise
        except Exception as exc:
            # Wrap non-timeout errors so callers see a consistent surface.
            raise exc

    async def call_async(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Asynchronous variant using asyncio.wait_for."""
        loop = asyncio.get_event_loop()
        try:
            return await asyncio.wait_for(
                loop.run_in_executor(None, self.call_fn, tool_name, arguments),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise MCPTimeoutError(
                f"MCP call {tool_name} timed out after {self.timeout_seconds}s",
                server=self.server,
                tool=tool_name,
            ) from exc
