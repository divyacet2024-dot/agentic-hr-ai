"""Structured audit logging for every MCP request/response (Phase 6).

Logs each MCP tool invocation with a timestamp, server, tool, request id,
duration, status, and error. Sensitive PII fields (name, email, phone, address,
etc.) are redacted from the logged arguments to prevent leaking candidate data.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional

# Keys whose values are redacted before logging MCP arguments.
_REDACTED_KEYS = {
    "name",
    "email",
    "phone",
    "phone_number",
    "candidate_name",
    "candidate_email",
    "candidate_phone",
    "address",
    "password",
    "token",
    "authorization",
    "api_key",
    "ssn",
}

# Keys that are always stripped entirely (their presence is enough).
_DROP_KEYS = {"password", "token", "authorization", "api_key"}


def _redact(value: Any, path: str = "") -> Any:
    """Return a deep copy of `value` with PII keys redacted."""
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for key, item in value.items():
            key_lower = str(key).lower()
            if key_lower in _DROP_KEYS:
                cleaned[key] = "[REDACTED]"
                continue
            if key_lower in _REDACTED_KEYS:
                cleaned[key] = "[REDACTED]"
                continue
            cleaned[key] = _redact(item, f"{path}.{key}")
        return cleaned
    if isinstance(value, list):
        return [_redact(item, path) for item in value]
    return value


class AuditLogger:
    """Structured logger for MCP requests and responses.

    Single responsibility: audit logging only. It does not influence the
    success/failure of tool calls.
    """

    def __init__(self, logger: Optional[logging.Logger] = None, enabled: bool = True) -> None:
        self.logger = logger or logging.getLogger("mcp.audit")
        self.enabled = enabled
        self._lock = threading.Lock()
        self._records: List[Dict[str, Any]] = []

    def log_request(self, server: str, tool: str, arguments: Dict[str, Any], request_id: str = "") -> None:
        """Log an outgoing MCP request with redacted arguments."""
        if not self.enabled:
            return
        record = {
            "event": "mcp_request",
            "server": server,
            "tool": tool,
            "request_id": request_id,
            "timestamp": time.time(),
            "arguments": _redact(arguments or {}),
        }
        self._append(record)
        self.logger.info("MCP request: %s", json.dumps(record))

    def log_response(
        self,
        server: str,
        tool: str,
        request_id: str,
        success: bool,
        duration_ms: float,
        error: Optional[str] = None,
        used_fallback: bool = False,
        fallback_reason: Optional[str] = None,
    ) -> None:
        """Log a completed MCP response/error."""
        if not self.enabled:
            return
        record = {
            "event": "mcp_response",
            "server": server,
            "tool": tool,
            "request_id": request_id,
            "timestamp": time.time(),
            "success": success,
            "duration_ms": round(duration_ms, 2),
            "error": error,
            "used_fallback": used_fallback,
            "fallback_reason": fallback_reason,
        }
        self._append(record)
        self.logger.info("MCP response: %s", json.dumps(record))

    def get_records(self) -> List[Dict[str, Any]]:
        """Return the in-memory audit trail (for diagnostics/tests)."""
        with self._lock:
            return list(self._records)

    def summary(self) -> Dict[str, Any]:
        """Return a compact summary of the audit trail."""
        with self._lock:
            total = len(self._records)
            requests = sum(1 for r in self._records if r.get("event") == "mcp_request")
            responses = sum(1 for r in self._records if r.get("event") == "mcp_response")
            failures = sum(1 for r in self._records if r.get("event") == "mcp_response" and not r.get("success"))
            fallbacks = sum(1 for r in self._records if r.get("event") == "mcp_response" and r.get("used_fallback"))
        return {
            "total_records": total,
            "requests": requests,
            "responses": responses,
            "failures": failures,
            "fallbacks": fallbacks,
        }

    def _append(self, record: Dict[str, Any]) -> None:
        with self._lock:
            self._records.append(record)


# Module-level singleton so the whole app shares one audit trail.
audit_logger = AuditLogger()
