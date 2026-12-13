"""Job applications and general-pool resume intake records."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CandidateApplication(TenantScoped, Base):
    __tablename__ = "candidate_applications"
    __table_args__ = (
        UniqueConstraint("tenant_id", "application_scope", "resume_sha256", name="uq_application_scope_resume"),
        UniqueConstraint(
            "tenant_id", "application_scope", "source", "applicant_id",
            name="uq_application_scope_source_applicant",
        ),
        Index(
            "uq_application_scope_source_reference",
            "tenant_id", "application_scope", "source", "source_reference", unique=True,
            sqlite_where=text("source_reference IS NOT NULL"),
            postgresql_where=text("source_reference IS NOT NULL"),
        ),
        Index("ix_candidate_applications_requirement_status", "requirement_id", "status"),
        Index("ix_candidate_applications_candidate", "candidate_profile_id"),
    )

    application_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    requirement_id: Mapped[str | None] = mapped_column(
        ForeignKey("hiring_requirements.requirement_id"), nullable=True
    )
    application_scope: Mapped[str] = mapped_column(String(36), nullable=False)
    candidate_profile_id: Mapped[str | None] = mapped_column(
        ForeignKey("candidate_profiles.profile_id"), nullable=True
    )
    applicant_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    applicant_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    normalized_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    applicant_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resume_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resume_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    job_role: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    consent_for_ai: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    match_details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
