"""Persisted integration credentials and recruitment workflow activity."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class IntakeApiKey(TenantScoped, Base):
    __tablename__ = "intake_api_keys"
    __table_args__ = (Index("ix_intake_api_keys_owner_active", "owner_id", "revoked_at"),)

    key_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApplicantSourceConnector(TenantScoped, Base):
    __tablename__ = "applicant_source_connectors"
    __table_args__ = (Index("ix_applicant_source_connectors_enabled", "enabled"),)

    source_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ApplicantSourceSyncAudit(TenantScoped, Base):
    __tablename__ = "applicant_source_sync_audits"
    __table_args__ = (Index("ix_applicant_source_sync_source_started", "source_id", "started_at"),)

    sync_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    source_id: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    attempts: Mapped[int] = mapped_column(default=1, nullable=False)
    received: Mapped[int] = mapped_column(default=0, nullable=False)
    created: Mapped[int] = mapped_column(default=0, nullable=False)
    duplicates: Mapped[int] = mapped_column(default=0, nullable=False)
    failed: Mapped[int] = mapped_column(default=0, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class WorkflowActivity(TenantScoped, Base):
    __tablename__ = "workflow_activity"
    __table_args__ = (Index("ix_workflow_activity_created", "created_at"),)

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    requirement_id: Mapped[str | None] = mapped_column(
        ForeignKey("hiring_requirements.requirement_id"), nullable=True
    )
    application_id: Mapped[str | None] = mapped_column(
        ForeignKey("candidate_applications.application_id"), nullable=True
    )
    candidate_profile_id: Mapped[str | None] = mapped_column(
        ForeignKey("candidate_profiles.profile_id"), nullable=True
    )
    interview_id: Mapped[str | None] = mapped_column(
        ForeignKey("interviews.interview_id"), nullable=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


__all__ = ["IntakeApiKey", "WorkflowActivity", "ApplicantSourceConnector", "ApplicantSourceSyncAudit"]
