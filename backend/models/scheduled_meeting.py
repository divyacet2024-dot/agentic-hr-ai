"""Durable calendar scheduling requests and idempotency keys."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base
from tenancy import TenantScoped


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ScheduledMeeting(TenantScoped, Base):
    __tablename__ = "scheduled_meetings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_scheduled_meeting_idempotency"),
        UniqueConstraint("confirmation_key", name="uq_scheduled_meeting_confirmation"),
        Index("ix_scheduled_meetings_status", "status", "created_at"),
    )

    meeting_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    interview_id: Mapped[str] = mapped_column(
        ForeignKey("interviews.interview_id"), nullable=False, unique=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmation_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hiring_manager_email: Mapped[str] = mapped_column(String(320), nullable=False)
    candidate_email: Mapped[str] = mapped_column(String(320), nullable=False)
    proposed_slots: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    confirmed_slot_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_slot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="slots_proposed")
    calendar_event_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reminders_sent: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
