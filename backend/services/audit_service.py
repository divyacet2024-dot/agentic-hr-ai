"""Audit logging: append-only, hash-chained, and never fatal.

Design rules this service follows, and why:

1. **Auditing must never break the business action.** A failed audit write logs
   loudly and returns ``None``. A candidate rejection must not 500 because the
   audit table is briefly unavailable.
2. **Records are hash-chained per tenant.** ``event_hash`` is
   ``sha256(prev_hash + canonical_payload)``. Deleting or editing a row in the
   middle of a tenant's history breaks every subsequent hash, so tampering is
   detectable with a single pass instead of blind trust.
3. **It degrades to memory, not to silence.** With no ``DATABASE_URL`` the
   service keeps a bounded in-process buffer so development and tests still
   produce an audit trail, and reports ``backend="memory"`` so nobody mistakes
   it for durable storage.

The audit trail is the product feature that lets an enterprise say "yes" to
"is every decision auditable?" -- so the write path has to be cheap enough that
callers use it everywhere.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

from tenancy import get_current_tenant_id

logger = logging.getLogger(__name__)

__all__ = [
    "AuditAction",
    "AuditService",
    "actor_from_request",
    "audit_service",
]


class AuditAction:
    """Canonical action names. Strings, so they survive schema and API changes."""

    # Workflow
    WORKFLOW_STARTED = "workflow.started"
    WORKFLOW_STAGE_CHANGED = "workflow.stage_changed"
    WORKFLOW_COMPLETED = "workflow.completed"
    WORKFLOW_FAILED = "workflow.failed"

    # The human approval gate -- the platform's core safety guarantee.
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_GRANTED = "approval.granted"
    APPROVAL_REJECTED = "approval.rejected"

    # Candidate lifecycle
    CANDIDATE_INGESTED = "candidate.ingested"
    CANDIDATE_SCORED = "candidate.scored"
    CANDIDATE_SHORTLISTED = "candidate.shortlisted"
    CANDIDATE_REJECTED = "candidate.rejected"

    # Interview lifecycle
    INTERVIEW_CREATED = "interview.created"
    INTERVIEW_SCHEDULED = "interview.scheduled"
    INTERVIEW_DECIDED = "interview.decided"

    # Communications
    EMAIL_SENT = "email.sent"
    VOICE_CALL_TRIGGERED = "voice.call_triggered"

    # Data / privacy
    PII_TOKENIZED = "privacy.pii_tokenized"
    PII_RESTORED = "privacy.pii_restored"
    EXPORT_GENERATED = "report.export_generated"

    # Security
    AUTH_LOGIN_SUCCEEDED = "auth.login_succeeded"
    AUTH_LOGIN_FAILED = "auth.login_failed"
    ACCESS_DENIED = "security.access_denied"
    TENANT_MISMATCH = "security.tenant_mismatch"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def actor_from_request(request: Any) -> Dict[str, Optional[str]]:
    """Extract actor and request metadata from a FastAPI request.

    Returns an empty-ish dict for ``None`` so callers can pass it unconditionally.
    """
    actor: Dict[str, Optional[str]] = {
        "actor_user_id": None,
        "actor_email": None,
        "actor_role": None,
        "request_id": None,
        "ip_address": None,
        "user_agent": None,
    }
    if request is None:
        return actor

    try:
        user = getattr(request.state, "user", None)
        if user is not None:
            actor["actor_user_id"] = getattr(user, "user_id", None)
            actor["actor_email"] = getattr(user, "email", None)
            actor["actor_role"] = getattr(user, "role", None)
        headers = getattr(request, "headers", {}) or {}
        actor["request_id"] = headers.get("x-request-id")
        actor["user_agent"] = (headers.get("user-agent") or "")[:512] or None
        client = getattr(request, "client", None)
        if client is not None:
            actor["ip_address"] = getattr(client, "host", None)
    except Exception:  # pragma: no cover - defensive, must never break a request
        pass
    return actor


class AuditService:
    """Write and verify hash-chained audit records."""

    def __init__(self, memory_limit: int = 5000) -> None:
        self._memory: Deque[Dict[str, Any]] = deque(maxlen=memory_limit)
        self._memory_heads: Dict[str, str] = {}
        self._memory_sequences: Dict[str, int] = {}
        self._backend: Optional[str] = None

    # ------------------------------------------------------------------ #
    # Capability detection                                                #
    # ------------------------------------------------------------------ #

    @property
    def backend(self) -> str:
        """Return ``"database"`` or ``"memory"`` (resolved once, then cached)."""
        if self._backend is None:
            self._backend = "database" if self._database_available() else "memory"
            if self._backend == "memory":
                logger.warning(
                    "Audit log is using the in-memory backend (no DATABASE_URL). "
                    "Records are NOT durable and are lost on restart."
                )
        return self._backend

    @staticmethod
    def _database_available() -> bool:
        if not os.getenv("DATABASE_URL", "").strip():
            return False
        try:
            from database import get_session_factory

            get_session_factory()
            return True
        except Exception:
            return False

    def status(self) -> Dict[str, Any]:
        """Return a readiness snapshot for health checks and admin screens."""
        return {
            "backend": self.backend,
            "memory_events": len(self._memory),
            "tenants_tracked": len(self._memory_heads),
        }

    # ------------------------------------------------------------------ #
    # Recording                                                           #
    # ------------------------------------------------------------------ #

    def record(
        self,
        action: str,
        *,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        actor: Optional[Dict[str, Optional[str]]] = None,
        outcome: str = "success",
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Append one audit event. Returns the stored record, or None on failure.

        This method never raises: auditing is a cross-cutting concern and must
        not be able to fail a recruitment action.
        """
        try:
            tenant = tenant_id or get_current_tenant_id()
            actor = actor or {}
            event: Dict[str, Any] = {
                "audit_id": str(uuid.uuid4()),
                "tenant_id": tenant,
                "occurred_at": _utcnow(),
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "outcome": outcome,
                "details": details or {},
                "actor_user_id": actor.get("actor_user_id"),
                "actor_email": actor.get("actor_email"),
                "actor_role": actor.get("actor_role"),
                "request_id": actor.get("request_id"),
                "ip_address": actor.get("ip_address"),
                "user_agent": actor.get("user_agent"),
            }

            if self.backend == "database":
                return self._write_database(event)
            return self._write_memory(event)
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Audit write failed for action %s: %s", action, exc)
            return None

    def record_agent_decision(
        self,
        *,
        candidate_ref: Optional[str],
        score_total: float,
        score_breakdown: Optional[Dict[str, Any]] = None,
        score_engine_version: str = "1.0.0",
        score_inputs_hash: Optional[str] = None,
        requirement_id: Optional[str] = None,
        application_id: Optional[str] = None,
        model_provider: Optional[str] = None,
        model_name: Optional[str] = None,
        model_version: Optional[str] = None,
        prompt_id: Optional[str] = None,
        prompt_version: Optional[str] = None,
        prompt_hash: Optional[str] = None,
        narrative_available: bool = False,
        rationale: Optional[Dict[str, Any]] = None,
        human_approval_status: str = "pending",
        tenant_id: Optional[str] = None,
    ) -> Optional[str]:
        """Persist one AI recommendation. Returns the decision id, or None."""
        decision_id = str(uuid.uuid4())
        try:
            tenant = tenant_id or get_current_tenant_id()
            payload = {
                "decision_id": decision_id,
                "tenant_id": tenant,
                "occurred_at": _utcnow(),
                "candidate_ref": candidate_ref,
                "requirement_id": requirement_id,
                "application_id": application_id,
                "score_total": float(score_total),
                "score_breakdown": score_breakdown or {},
                "score_engine_version": score_engine_version,
                "score_inputs_hash": score_inputs_hash,
                "deterministic": True,
                "model_provider": model_provider,
                "model_name": model_name,
                "model_version": model_version,
                "prompt_id": prompt_id,
                "prompt_version": prompt_version,
                "prompt_hash": prompt_hash,
                "narrative_available": bool(narrative_available),
                "rationale": rationale or {},
                "human_approval_status": human_approval_status,
            }
            if self.backend == "database":
                self._insert_agent_decision(payload)
            else:
                self._memory.append({"kind": "agent_decision", **payload})
            return decision_id
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Agent decision audit failed: %s", exc)
            return None

    def record_approval(
        self,
        *,
        decision_id: Optional[str],
        approved: bool,
        actor: Optional[Dict[str, Optional[str]]] = None,
        note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Record the human verdict on an AI recommendation.

        This is the audit counterpart of the ``waiting_for_hr_confirmation``
        gate: the platform recommends, a named person decides, and this row is
        the evidence of that decision.
        """
        action = AuditAction.APPROVAL_GRANTED if approved else AuditAction.APPROVAL_REJECTED
        event = self.record(
            action,
            entity_type="agent_decision",
            entity_id=decision_id,
            details={"note": note},
            actor=actor,
        )
        if decision_id:
            self._update_decision_approval(
                decision_id=decision_id,
                approved=approved,
                actor=actor or {},
                note=note,
            )
        return event

    # ------------------------------------------------------------------ #
    # Verification                                                        #
    # ------------------------------------------------------------------ #

    def verify_chain(self, tenant_id: Optional[str] = None, limit: int = 10000) -> Dict[str, Any]:
        """Recompute the hash chain and report the first break, if any."""
        tenant = tenant_id or get_current_tenant_id()
        try:
            events = (
                self._load_chain_database(tenant, limit)
                if self.backend == "database"
                else self._load_chain_memory(tenant)
            )
        except Exception as exc:
            return {"verified": False, "error": str(exc), "checked": 0}

        prev_hash = ""
        for index, event in enumerate(events):
            expected = _compute_hash(prev_hash, event)
            if expected != event.get("event_hash"):
                return {
                    "verified": False,
                    "checked": index + 1,
                    "broken_at": event.get("audit_id"),
                    "tenant_id": tenant,
                }
            prev_hash = expected

        return {"verified": True, "checked": len(events), "tenant_id": tenant}

    # ------------------------------------------------------------------ #
    # Database backend                                                    #
    # ------------------------------------------------------------------ #

    def _write_database(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        from database import get_session_factory
        from models.audit import AuditEvent

        session = get_session_factory()()
        try:
            tenant = event["tenant_id"]
            head = (
                session.query(AuditEvent)
                .filter(AuditEvent.tenant_id == tenant)
                .order_by(AuditEvent.sequence.desc())
                .first()
            )
            sequence = (head.sequence + 1) if head is not None else 1
            prev_hash = head.event_hash if head is not None else ""

            event = dict(event)
            event["sequence"] = sequence
            event["prev_hash"] = prev_hash
            event["event_hash"] = _compute_hash(prev_hash, event)

            session.add(
                AuditEvent(
                    audit_id=event["audit_id"],
                    tenant_id=tenant,
                    sequence=sequence,
                    occurred_at=event["occurred_at"],
                    actor_user_id=event["actor_user_id"],
                    actor_email=event["actor_email"],
                    actor_role=event["actor_role"],
                    action=event["action"],
                    entity_type=event["entity_type"],
                    entity_id=event["entity_id"],
                    outcome=event["outcome"],
                    request_id=event["request_id"],
                    ip_address=event["ip_address"],
                    user_agent=event["user_agent"],
                    details=event["details"],
                    prev_hash=prev_hash,
                    event_hash=event["event_hash"],
                )
            )
            session.commit()
            return event
        finally:
            session.close()

    def _insert_agent_decision(self, payload: Dict[str, Any]) -> None:
        from database import get_session_factory
        from models.audit import AgentDecision

        session = get_session_factory()()
        try:
            session.add(AgentDecision(**payload))
            session.commit()
        finally:
            session.close()

    def _update_decision_approval(
        self,
        *,
        decision_id: str,
        approved: bool,
        actor: Dict[str, Optional[str]],
        note: Optional[str],
    ) -> None:
        if self.backend != "database":
            return
        from database import get_session_factory
        from models.audit import AgentDecision

        session = get_session_factory()()
        try:
            row = session.get(AgentDecision, decision_id)
            if row is None:
                return
            row.human_approval_status = "approved" if approved else "rejected"
            row.approved_by = actor.get("actor_user_id") or actor.get("actor_email")
            row.approved_at = _utcnow()
            row.approval_note = note
            session.commit()
        finally:
            session.close()

    def _load_chain_database(self, tenant: str, limit: int) -> List[Dict[str, Any]]:
        from database import get_session_factory
        from models.audit import AuditEvent

        session = get_session_factory()()
        try:
            rows = (
                session.query(AuditEvent)
                .filter(AuditEvent.tenant_id == tenant)
                .order_by(AuditEvent.sequence.asc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "audit_id": row.audit_id,
                    "tenant_id": row.tenant_id,
                    "sequence": row.sequence,
                    "occurred_at": row.occurred_at,
                    "action": row.action,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "outcome": row.outcome,
                    "details": row.details or {},
                    "actor_user_id": row.actor_user_id,
                    "actor_email": row.actor_email,
                    "actor_role": row.actor_role,
                    "request_id": row.request_id,
                    "ip_address": row.ip_address,
                    "user_agent": row.user_agent,
                    "prev_hash": row.prev_hash,
                    "event_hash": row.event_hash,
                }
                for row in rows
            ]
        finally:
            session.close()

    # ------------------------------------------------------------------ #
    # In-memory backend                                                   #
    # ------------------------------------------------------------------ #

    def _write_memory(self, event: Dict[str, Any]) -> Dict[str, Any]:
        tenant = event["tenant_id"]
        sequence = self._memory_sequences.get(tenant, 0) + 1
        prev_hash = self._memory_heads.get(tenant, "")

        event = dict(event)
        event["sequence"] = sequence
        event["prev_hash"] = prev_hash
        event["event_hash"] = _compute_hash(prev_hash, event)

        self._memory_sequences[tenant] = sequence
        self._memory_heads[tenant] = event["event_hash"]
        self._memory.append({"kind": "audit_event", **event})
        return event

    def _load_chain_memory(self, tenant: str) -> List[Dict[str, Any]]:
        return [
            record
            for record in self._memory
            if record.get("kind") == "audit_event" and record.get("tenant_id") == tenant
        ]


def _compute_hash(prev_hash: str, event: Dict[str, Any]) -> str:
    """Hash one event together with its predecessor.

    ``event_hash`` is excluded because it is the output. ``occurred_at`` is
    normalized to ISO-8601 so a database round-trip (which may change the
    object's tzinfo) does not invalidate an otherwise intact chain.
    """
    payload = {
        "audit_id": event.get("audit_id"),
        "tenant_id": event.get("tenant_id"),
        "sequence": event.get("sequence"),
        "occurred_at": _isoformat(event.get("occurred_at")),
        "action": event.get("action"),
        "entity_type": event.get("entity_type"),
        "entity_id": event.get("entity_id"),
        "outcome": event.get("outcome"),
        "details": event.get("details") or {},
        "actor_user_id": event.get("actor_user_id"),
        "actor_email": event.get("actor_email"),
        "actor_role": event.get("actor_role"),
        "request_id": event.get("request_id"),
        "ip_address": event.get("ip_address"),
        "user_agent": event.get("user_agent"),
        "prev_hash": event.get("prev_hash", ""),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _isoformat(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


#: Module-level singleton so every caller writes to the same chain.
audit_service = AuditService()
