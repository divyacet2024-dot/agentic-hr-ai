"""Persistent, requirement-scoped HR shortlist decisions."""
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


class CandidateShortlist(TenantScoped, Base):
    """Soft-state shortlist entry; it never owns or deletes a candidate profile."""
    __tablename__ = "candidate_shortlists"
    __table_args__ = (
        UniqueConstraint("requirement_id", "candidate_profile_id", name="uq_candidate_shortlist_requirement_profile"),
        CheckConstraint("status IN ('shortlisted', 'removed')", name="ck_candidate_shortlist_status"),
        Index("ix_candidate_shortlists_requirement_status", "requirement_id", "status"),
    )

    shortlist_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("hiring_requirements.requirement_id"), nullable=False)
    candidate_profile_id: Mapped[str] = mapped_column(ForeignKey("candidate_profiles.profile_id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="shortlisted")
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    decision_note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
