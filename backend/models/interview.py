"""Persistent AI screening interviews, calendar events, outbound mail and audits."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Interview(TenantScoped, Base):
    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint("question_count BETWEEN 3 AND 12", name="ck_interview_question_count"),
        Index("ix_interviews_requirement_status", "requirement_id", "status"),
        Index("ix_interviews_candidate", "candidate_profile_id"),
    )

    interview_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    requirement_id: Mapped[str] = mapped_column(
        ForeignKey("hiring_requirements.requirement_id"), nullable=False
    )
    candidate_profile_id: Mapped[str] = mapped_column(
        ForeignKey("candidate_profiles.profile_id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="questions_pending_review")
    question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    questions_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    answers_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    report_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    token_ciphertext: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    meeting_link: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    current_question_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_question_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hr_decision: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    hr_decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    hr_decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hr_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class InterviewCalendarEvent(TenantScoped, Base):
    __tablename__ = "interview_calendar_events"
    __table_args__ = (UniqueConstraint("interview_id", name="uq_calendar_event_interview"),)

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    interview_id: Mapped[str] = mapped_column(
        ForeignKey("interviews.interview_id"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    external_event_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    manager_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    meeting_link: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class InterviewOutbox(TenantScoped, Base):
    __tablename__ = "interview_outbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_interview_outbox_idempotency"),
        Index("ix_interview_outbox_status", "status", "created_at"),
    )

    message_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.interview_id"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    message_type: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class InterviewAuditLog(TenantScoped, Base):
    __tablename__ = "interview_audit_logs"
    __table_args__ = (Index("ix_interview_audit_interview_time", "interview_id", "occurred_at"),)

    audit_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.interview_id"), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    recipient: Mapped[str | None] = mapped_column(String(320), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class CalendarOAuthCredential(TenantScoped, Base):
    """OAuth credentials are encrypted before being persisted."""
    __tablename__ = "calendar_oauth_credentials"

    user_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scopes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class CalendarOAuthState(TenantScoped, Base):
    __tablename__ = "calendar_oauth_states"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)