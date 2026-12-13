"""Persistent, structured HR requirements for future candidate-pool searches."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HiringRequirement(TenantScoped, Base):
    """Saved evidence-based HR requirement; optional constraints stay nullable."""
    __tablename__ = "hiring_requirements"

    requirement_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    job_role: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    job_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    required_skills: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    minimum_experience_years: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    education: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    minimum_cgpa: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    requested_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    hiring_manager_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    report_recipients: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    interview_question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False, default="Asia/Kolkata")
    working_hours_start: Mapped[str] = mapped_column(String(5), nullable=False, default="10:00")
    working_hours_end: Mapped[str] = mapped_column(String(5), nullable=False, default="18:00")
    status: Mapped[str] = mapped_column(String(100), nullable=False, default="active")
    normalized_requirement: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
