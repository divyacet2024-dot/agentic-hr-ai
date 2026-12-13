"""Persistent requirement-scoped recruitment pipeline records."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CandidateRecruitment(TenantScoped, Base):
    """A candidate's lifecycle for one hiring requirement, separate from profile data."""
    __tablename__ = "candidate_recruitments"
    __table_args__ = (
        UniqueConstraint("requirement_id", "candidate_profile_id", name="uq_candidate_recruitment_requirement_profile"),
        CheckConstraint(
            "status IN ('shortlisted', 'waiting_list', 'interview_pending', 'interview_scheduled', "
            "'interviewed', 'selected', 'rejected', 'withdrawn')",
            name="ck_candidate_recruitment_status",
        ),
        Index("ix_candidate_recruitments_requirement_status", "requirement_id", "status"),
    )

    recruitment_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("hiring_requirements.requirement_id"), nullable=False)
    candidate_profile_id: Mapped[str] = mapped_column(ForeignKey("candidate_profiles.profile_id"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="shortlisted")
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    interview_notes: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)
