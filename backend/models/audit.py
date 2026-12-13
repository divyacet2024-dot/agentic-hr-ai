"""Append-only audit records for every decision the platform makes.

Two tables, two different questions:

* ``AuditEvent`` answers "who did what, when, and was it allowed?" -- one row
  per meaningful action, hash-chained per tenant so tampering is detectable.
* ``AgentDecision`` answers "why did the AI recommend this candidate?" -- the
  score, its inputs, the exact model and prompt version, and the human who
  approved or rejected it.

The split matters for enterprise review: security teams read ``audit_events``,
and works councils / regulators read ``agent_decisions``.

Rows are never updated or deleted. There is no ``updated_at`` column on
purpose -- an audit record that can be edited is not an audit record.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditEvent(TenantScoped, Base):
    """One immutable, hash-chained record of an action taken in the system."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_tenant_time", "tenant_id", "occurred_at"),
        Index("ix_audit_events_tenant_sequence", "tenant_id", "sequence"),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
        Index("ix_audit_events_action", "action"),
    )

    audit_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    #: Monotonic per-tenant counter. Makes gaps (deleted rows) visible.
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    # --- who ------------------------------------------------------------- #
    actor_user_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    actor_role: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    # --- what ------------------------------------------------------------ #
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False, default="success")

    # --- request context -------------------------------------------------- #
    request_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    details: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    # --- tamper evidence -------------------------------------------------- #
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    event_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", index=True
    )


class AgentDecision(TenantScoped, Base):
    """A recorded AI recommendation, its inputs, and the human verdict on it."""

    __tablename__ = "agent_decisions"
    __table_args__ = (
        Index("ix_agent_decisions_tenant_time", "tenant_id", "occurred_at"),
        Index("ix_agent_decisions_requirement", "requirement_id", "occurred_at"),
        Index("ix_agent_decisions_candidate", "candidate_ref"),
        Index("ix_agent_decisions_approval", "human_approval_status"),
    )

    decision_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    # --- subject ---------------------------------------------------------- #
    #: Opaque reference (profile id or tokenized name) -- never raw PII.
    candidate_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    application_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    # --- the number ------------------------------------------------------- #
    score_total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_breakdown: Mapped[Dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    score_engine_version: Mapped[str] = mapped_column(
        String(40), nullable=False, default="1.0.0"
    )
    score_inputs_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: True when the score came from arithmetic rather than a model response.
    deterministic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # --- the words -------------------------------------------------------- #
    model_provider: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    model_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model_version: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    prompt_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    prompt_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    narrative_available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    rationale: Mapped[Dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )

    # --- the human -------------------------------------------------------- #
    human_approval_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending"
    )
    approved_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approval_note: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)
