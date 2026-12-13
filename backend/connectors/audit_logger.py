"""Structured audit logging for connector requests/responses (Phase 10).

Logs each connector operation with a timestamp, connector, operation, request
id, duration, and status. Sensitive fields (secrets, tokens, PII) are redacted
from logged arguments to prevent leaking credentials or candidate data.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional

# Keys whose values are redacted before logging connector arguments.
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
    "access_token",
    "refresh_token",
    "authorization",
    "api_key",
    "apikey",
    "secret",
    "client_secret",
    "client_id",
    "ssn",
}

# Keys that are always stripped entirely (their presence is enough).
_DROP_KEYS = {"password", "token", "access_token", "refresh_token", "authorization", "api_key", "secret", "client_secret"}


def _redact(value: Any, path: str = "") -> Any:
    """Return a deep copy of `value` with secret/PII keys redacted."""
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


class ConnectorAuditLogger:
    """Structured logger for connector operations.

    Single responsibility: audit logging only. It does not influence the
    success/failure of connector executions.
    """

    def __init__(self, logger: Optional[logging.Logger] = None, enabled: bool = True) -> None:
        self.logger = logger or logging.getLogger("connectors.audit")
        self.enabled = enabled
        self._lock = threading.Lock()
        self._records: List[Dict[str, Any]] = []

    def log_request(self, connector: str, operation: str, params: Dict[str, Any], request_id: str = "") -> None:
        """Log an outgoing connector request with redacted params."""
        if not self.enabled:
            return
        record = {
            "event": "connector_request",
            "connector": connector,
            "operation": operation,
            "request_id": request_id,
            "timestamp": time.time(),
            "params": _redact(params or {}),
        }
        self._append(record)
        self.logger.info("Connector request: %s", json.dumps(record))

    def log_response(
        self,
        connector: str,
        operation: str,
        request_id: str,
        success: bool,
        duration_ms: float,
        error: Optional[str] = None,
    ) -> None:
        """Log a completed connector response/error."""
        if not self.enabled:
            return
        record = {
            "event": "connector_response",
            "connector": connector,
            "operation": operation,
            "request_id": request_id,
            "timestamp": time.time(),
            "success": success,
            "duration_ms": round(duration_ms, 2),
            "error": error,
        }
        self._append(record)
        self.logger.info("Connector response: %s", json.dumps(record))

    def log_import(
        self,
        *,
        actor_id: str,
        source: str,
        file_format: str,
        digest: str,
        accepted_count: int,
        duplicate_count: int,
        rejected_count: int,
        outcome: str,
        error_code: Optional[str] = None,
    ) -> None:
        """Record import metadata only; applicant payloads are never accepted."""
        if not self.enabled:
            return
        record = {
            "event": "applicant_import",
            "actor_id": actor_id,
            "source": source,
            "file_format": file_format,
            "digest": digest,
            "accepted_count": accepted_count,
            "duplicate_count": duplicate_count,
            "rejected_count": rejected_count,
            "outcome": outcome,
            "error_code": error_code,
            "timestamp": time.time(),
        }
        self._append(record)
        self.logger.info("Applicant import: %s", json.dumps(record))

    def log_internship_sync(
        self,
        *,
        actor_id: str,
        source: str,
        operation: str,
        success: bool,
        accepted_count: int,
        duplicate_count: int,
        rejected_count: int,
        persisted_count: int,
        error_code: Optional[str] = None,
    ) -> None:
        """Record synchronization metadata only; applicant payloads are excluded."""
        if not self.enabled:
            return
        record = {
            "event": "internship_source_sync", "actor_id": actor_id,
            "source": source, "operation": operation, "success": success,
            "accepted_count": accepted_count, "duplicate_count": duplicate_count,
            "rejected_count": rejected_count, "persisted_count": persisted_count,
            "error_code": error_code, "timestamp": time.time(),
        }
        self._append(record)
        self.logger.info("Internship source sync: %s", json.dumps(record))

    def log_internship_sync_batch(
        self,
        *,
        actor_id: str,
        requested_sources: List[str],
        eligible_sources: List[str],
        successful_sources: int,
        failed_sources: int,
        candidate_count: int,
        error_code: Optional[str] = None,
    ) -> None:
        """Log only source-level orchestration metadata, never applicant rows."""
        if not self.enabled:
            return
        record = {
            "event": "internship_source_sync_batch", "actor_id": actor_id,
            "operation": "sync_sources", "requested_sources": list(requested_sources),
            "eligible_sources": list(eligible_sources), "successful_sources": successful_sources,
            "failed_sources": failed_sources, "candidate_count": candidate_count,
            "error_code": error_code, "timestamp": time.time(),
        }
        self._append(record)
        self.logger.info("Internship source sync batch: %s", json.dumps(record))

    def log_source_configuration_checked(self, *, source: str, configured: bool) -> None:
        """Record a configuration check without recording endpoint or secret values."""
        if not self.enabled:
            return
        record = {"event": "source_configuration_checked", "source": source,
                  "configured": configured, "timestamp": time.time()}
        self._append(record)
        self.logger.info("Source configuration checked: %s", json.dumps(record))

    def log_integration_unavailable(self, *, source: str, operation: str, error_code: str) -> None:
        """Record a safe unavailable state without connector error payloads."""
        if not self.enabled:
            return
        record = {"event": "integration_unavailable", "source": source,
                  "operation": operation, "error_code": error_code, "timestamp": time.time()}
        self._append(record)
        self.logger.info("Integration unavailable: %s", json.dumps(record))

    def log_candidate_shortlist(
        self, *, actor_id: str, requirement_id: str, candidate_profile_id: str,
        source: str, action: str, outcome: str,
    ) -> None:
        """Record shortlist metadata only; no candidate payload or contact data."""
        if not self.enabled:
            return
        record = {
            "event": "candidate_shortlist", "actor_id": actor_id,
            "requirement_id": requirement_id, "candidate_profile_id": candidate_profile_id,
            "source": source, "action": action, "outcome": outcome,
            "timestamp": time.time(),
        }
        self._append(record)
        self.logger.info("Candidate shortlist: %s", json.dumps(record))

    def log_candidate_recruitment(
        self, *, actor_id: str, requirement_id: str, candidate_profile_id: str,
        recruitment_id: str, source: str, previous_status: Optional[str],
        new_status: str, action: str, outcome: str,
    ) -> None:
        """Record pipeline metadata without notes, PII, or candidate evidence."""
        if not self.enabled: return
        record = {"event": "candidate_recruitment", "actor_id": actor_id,
                  "requirement_id": requirement_id, "candidate_profile_id": candidate_profile_id,
                  "recruitment_id": recruitment_id, "source": source,
                  "previous_status": previous_status, "new_status": new_status,
                  "action": action, "outcome": outcome, "timestamp": time.time()}
        self._append(record)
        self.logger.info("Candidate recruitment: %s", json.dumps(record))

    def log_candidate_profile_import(
        self, *, actor_id: str, source: str, total_files: int, processed: int,
        created: int, updated: int, duplicates: int, failed: int,
        outcome: str, error_code: Optional[str] = None,
    ) -> None:
        """Record resume-import counts only; files and profile evidence are excluded."""
        if not self.enabled:
            return
        record = {
            "event": "candidate_profile_import", "actor_id": actor_id,
            "source": source, "total_files": total_files, "processed": processed,
            "created": created, "updated": updated, "duplicates": duplicates,
            "failed": failed, "outcome": outcome, "error_code": error_code,
            "timestamp": time.time(),
        }
        self._append(record)
        self.logger.info("Candidate profile import: %s", json.dumps(record))

    def get_records(self) -> List[Dict[str, Any]]:
        """Return the in-memory audit trail (for diagnostics/tests)."""
        with self._lock:
            return list(self._records)

    def summary(self) -> Dict[str, Any]:
        """Return a compact summary of the audit trail."""
        with self._lock:
            total = len(self._records)
            requests = sum(1 for r in self._records if r.get("event") == "connector_request")
            responses = sum(1 for r in self._records if r.get("event") == "connector_response")
            failures = sum(1 for r in self._records if r.get("event") == "connector_response" and not r.get("success"))
        return {
            "total_records": total,
            "requests": requests,
            "responses": responses,
            "failures": failures,
        }

    def _append(self, record: Dict[str, Any]) -> None:
        with self._lock:
            self._records.append(record)


# Module-level singleton so the whole app shares one audit trail.
connector_audit_logger = ConnectorAuditLogger()
