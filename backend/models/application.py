"""Application model linking a candidate to a job."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Application(TenantScoped, Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("tenant_id", "job_id", "candidate_email", name="uq_application_job_email"),
        Index("ix_applications_job_id", "job_id"),
        Index("ix_applications_status", "status"),
    )

    application_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    job_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("jobs.job_id"), nullable=True)
    candidate_email: Mapped[str] = mapped_column(String(320), nullable=False)
    candidate_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    resume_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    resume_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="careers_page")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="received")
    match_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    match_details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    consent_ai_screening: Mapped[bool] = mapped_column(nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)
