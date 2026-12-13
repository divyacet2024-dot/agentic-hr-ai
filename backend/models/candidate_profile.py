"""Persistent, source-aware candidate profiles derived from approved evidence."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import DateTime, Float, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CandidateProfile(TenantScoped, Base):
    """Reusable candidate evidence from a resume or an authorized source.

    Stable source references, resume digests, and normalized emails are used
    for duplicate prevention. Email matches are not identity verification.
    """
    __tablename__ = "candidate_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "source", "applicant_id", name="uq_candidate_profile_source_applicant"),
        UniqueConstraint("tenant_id", "resume_sha256", name="uq_candidate_profile_resume_sha256"),
        Index("ix_candidate_profiles_source_reference", "source", "source_reference"),
        Index("ix_candidate_profiles_resume_sha256", "resume_sha256"),
        Index("ix_candidate_profiles_normalized_email", "normalized_email"),
    )

    profile_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    applicant_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    resume_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    normalized_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    skills: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    education: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    projects: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    experience: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    cgpa: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    raw_data: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    extraction_status: Mapped[str] = mapped_column(String(100), nullable=False, default="parsed")
    profile_status: Mapped[str] = mapped_column(String(100), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
