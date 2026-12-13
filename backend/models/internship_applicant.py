"""Persistent representation of a normalized internship applicant."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import DateTime, Float, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class InternshipApplicantRecord(TenantScoped, Base):
    """Stored applicant data from an official connector or approved integration."""

    __tablename__ = "internship_applicants"
    __table_args__ = (
        UniqueConstraint("source", "applicant_id", name="uq_internship_applicant_source_id"),
        Index("ix_internship_applicants_source_applicant_id", "source", "applicant_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Nullable source identifiers deliberately do not collide: no stable source
    # identity means the record must be kept rather than guessed as a duplicate.
    applicant_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    candidate_name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    college: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    course: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    duration: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    stipend: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    skills: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(100), nullable=False, default="pending")
    raw_data: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
