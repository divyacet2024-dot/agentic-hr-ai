"""Database-backed, idempotent scheduling after human interview approval."""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from auth import auth_service
from database import get_session_factory
from models.candidate_profile import CandidateProfile
from models.hiring_requirement import HiringRequirement
from models.interview import Interview, InterviewAuditLog
from models.scheduled_meeting import ScheduledMeeting

logger = logging.getLogger(__name__)


class SchedulingServiceError(RuntimeError):
    """A scheduling request cannot proceed or its state is invalid."""


class SchedulingService:
    """Persist proposals and confirmations with unique database idempotency keys."""

    def __init__(
        self,
        email_service=None,
        calendar_service=None,
        voice_service=None,
        *,
        session_factory=None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.email_service = email_service
        self.calendar_service = calendar_service
        self.voice_service = voice_service
        self.session_factory = session_factory
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def propose_slots(
        self,
        evaluation_id: str,
        hiring_manager_email: str,
        candidate_email: str,
    ) -> dict[str, Any]:
        normalized_manager = self._normalize_email(hiring_manager_email)
        normalized_candidate = self._normalize_email(candidate_email)
        idempotency_key = self._digest(
            f"{evaluation_id}:{normalized_manager}:{normalized_candidate}"
        )
        factory = self._factory()

        with factory() as session:
            existing = session.scalar(select(ScheduledMeeting).where(
                ScheduledMeeting.idempotency_key == idempotency_key
            ))
            if existing:
                return self._proposal_view(existing, reused=True)

            interview = session.get(Interview, evaluation_id)
            if (
                interview is None
                or interview.status != "completed"
                or not interview.report_json
                or interview.hr_decision != "approved"
            ):
                raise SchedulingServiceError("approved_completed_evaluation_required")
            candidate = session.get(CandidateProfile, interview.candidate_profile_id)
            requirement = session.get(HiringRequirement, interview.requirement_id)
            if candidate is None or self._normalize_email(candidate.email or "") != normalized_candidate:
                raise SchedulingServiceError("candidate_email_mismatch")
            manager = auth_service.get_user(requirement.hiring_manager_id) if requirement and requirement.hiring_manager_id else None
            if manager is None or not manager.is_active or manager.role not in {"admin", "hr_manager"}:
                raise SchedulingServiceError("authorized_hiring_manager_required")
            if self._normalize_email(manager.email) != normalized_manager:
                raise SchedulingServiceError("hiring_manager_email_mismatch")
            timezone_name = requirement.timezone if requirement else "Asia/Kolkata"
            slots = self._available_slots(normalized_manager, timezone_name)
            if not slots:
                raise SchedulingServiceError("no_interview_slots_available")
            meeting = ScheduledMeeting(
                interview_id=evaluation_id,
                idempotency_key=idempotency_key,
                hiring_manager_email=normalized_manager,
                candidate_email=normalized_candidate,
                proposed_slots=slots,
                status="slots_proposed",
            )
            session.add(meeting)
            try:
                session.commit()
                session.refresh(meeting)
            except IntegrityError:
                session.rollback()
                existing = session.scalar(select(ScheduledMeeting).where(
                    ScheduledMeeting.idempotency_key == idempotency_key
                ))
                if existing is None:
                    raise
                return self._proposal_view(existing, reused=True)
            meeting_id = meeting.meeting_id
            view = self._proposal_view(meeting)

        self._send_slot_proposal(normalized_candidate, meeting_id, slots)
        return view

    def confirm_slot(self, meeting_id: str, slot_index: int) -> dict[str, Any]:
        factory = self._factory()
        with factory() as session:
            meeting = session.get(ScheduledMeeting, meeting_id)
            if meeting is None:
                return {"error": "Meeting not found"}
            slots = list(meeting.proposed_slots or [])
            if isinstance(slot_index, bool) or slot_index < 0 or slot_index >= len(slots):
                return {"error": "Invalid slot index"}
            if meeting.status == "confirmed":
                if meeting.confirmed_slot_index == slot_index:
                    return self._confirmation_view(meeting, "already_confirmed")
                return {"error": "Meeting is already confirmed for a different slot"}
            if meeting.status == "confirming":
                return {"status": "confirmation_in_progress", "meeting_id": meeting_id}
            if meeting.status != "slots_proposed":
                return {"error": "Meeting is not awaiting slot confirmation"}

            slot = slots[slot_index]
            confirmation_key = self._digest(f"{meeting_id}:{slot['start']}")
            meeting.confirmation_key = confirmation_key
            meeting.confirmed_slot_index = slot_index
            meeting.confirmed_slot = slot
            meeting.status = "confirming"
            session.commit()
            candidate_email = meeting.candidate_email
            manager_email = meeting.hiring_manager_email

        try:
            event_id = self._create_calendar_event(slot, candidate_email, manager_email)
        except Exception as exc:
            with factory() as session:
                meeting = session.get(ScheduledMeeting, meeting_id)
                if meeting and meeting.status == "confirming":
                    meeting.status = "slots_proposed"
                    meeting.confirmation_key = None
                    meeting.confirmed_slot_index = None
                    meeting.confirmed_slot = None
                    session.commit()
            logger.exception("Could not create the confirmed interview event.")
            raise SchedulingServiceError("calendar_event_creation_failed") from exc

        with factory() as session:
            meeting = session.get(ScheduledMeeting, meeting_id)
            if meeting is None:
                raise SchedulingServiceError("meeting_not_found")
            if meeting.status != "confirming" or meeting.confirmation_key != confirmation_key:
                raise SchedulingServiceError("meeting_confirmation_state_changed")
            meeting.calendar_event_id = event_id
            meeting.status = "confirmed"
            session.commit()
            view = self._confirmation_view(meeting, "confirmed")
            confirmed_meeting = {
                "candidate_email": meeting.candidate_email,
                "hiring_manager_email": meeting.hiring_manager_email,
            }

        self._send_confirmation(confirmed_meeting, slot)
        return view

    def reschedule(self, meeting_id: str, new_slot_index: int) -> dict[str, Any]:
        factory = self._factory()
        with factory() as session:
            meeting = session.get(ScheduledMeeting, meeting_id)
            if meeting is None:
                return {"error": "Meeting not found"}
            old_event_id = meeting.calendar_event_id
            if meeting.status != "confirmed":
                return {"error": "Only confirmed meetings can be rescheduled"}
            meeting.status = "slots_proposed"
            meeting.calendar_event_id = None
            meeting.confirmation_key = None
            meeting.confirmed_slot = None
            meeting.confirmed_slot_index = None
            session.commit()
            emails = (meeting.candidate_email, meeting.hiring_manager_email)
        if old_event_id and self.calendar_service:
            self.calendar_service.cancel_event(old_event_id)
        return self.confirm_slot(meeting_id, new_slot_index)

    def cancel(self, meeting_id: str) -> dict[str, Any]:
        factory = self._factory()
        with factory() as session:
            meeting = session.get(ScheduledMeeting, meeting_id)
            if meeting is None:
                return {"error": "Meeting not found"}
            if meeting.status == "cancelled":
                return {"status": "already_cancelled", "meeting_id": meeting_id}
            event_id = meeting.calendar_event_id
            meeting.status = "cancelled"
            session.commit()
            emails = (meeting.candidate_email, meeting.hiring_manager_email)
        if event_id and self.calendar_service:
            self.calendar_service.cancel_event(event_id)
        for email in emails:
            self._send_email(email, "Interview cancelled", "The interview has been cancelled.")
        return {"status": "cancelled", "meeting_id": meeting_id}

    def send_reminders(self) -> list[dict[str, Any]]:
        now = self._as_utc(self.clock())
        sent = []
        with self._factory()() as session:
            meetings = session.scalars(select(ScheduledMeeting).where(
                ScheduledMeeting.status == "confirmed"
            )).all()
            for meeting in meetings:
                slot = meeting.confirmed_slot or {}
                if not slot.get("start"):
                    continue
                start = self._parse_datetime(slot["start"])
                reminders = list(meeting.reminders_sent or [])
                for hours_before in (24, 1):
                    if hours_before in reminders or now < start - timedelta(hours=hours_before):
                        continue
                    label = f"{hours_before}h"
                    body = f"Reminder: Your interview is in {hours_before} hour(s) at {slot['start']}."
                    for email in (meeting.candidate_email, meeting.hiring_manager_email):
                        subject = f"Interview reminder ({label})"
                        if email.casefold().endswith("@example.test"):
                            subject = f"[DEMO] {subject}"
                        delivered = self._send_email(email, subject, body)
                        session.add(InterviewAuditLog(
                            interview_id=meeting.interview_id,
                            action=f"reminder_{label}_{'sent' if delivered else 'not_sent'}",
                            details_json={"status": "sent" if delivered else "not_sent"},
                        ))
                    reminders.append(hours_before)
                    sent.append({"meeting_id": meeting.meeting_id, "hours_before": hours_before})
                    if hours_before == 1 and self.voice_service:
                        self.voice_service.call(meeting.candidate_email, "Your interview starts in 1 hour.")
                meeting.reminders_sent = reminders
            session.commit()
        return sent

    def send_rejection_email(self, candidate_email: str, evaluation_id: str) -> bool:
        return self._send_email(
            candidate_email,
            "Update on your application",
            "Thank you for your time. After careful review, we will not be moving forward at this time.",
        )

    def send_status_update(self, candidate_email: str, status: str) -> bool:
        return self._send_email(
            candidate_email,
            "Application status update",
            f"Your application status has been updated to: {status}.",
        )

    def _available_slots(self, manager_email: str, timezone_name: str) -> list[dict[str, str]]:
        if self.calendar_service is not None:
            availability = self.calendar_service.get_availability(manager_email, days=7)
            return list(availability.get("slots", []))[:3]
        zone = ZoneInfo(timezone_name)
        current = self._as_utc(self.clock()).astimezone(zone)
        local_day = current.date()
        slots = []
        for offset in range(1, 15):
            date = local_day + timedelta(days=offset)
            if date.weekday() >= 5:
                continue
            start = datetime.combine(date, time(10, 0), tzinfo=zone)
            end = start + timedelta(hours=1)
            slots.append({"start": start.isoformat(), "end": end.isoformat()})
            if len(slots) == 3:
                break
        return slots

    def _create_calendar_event(self, slot: dict[str, str], candidate: str, manager: str) -> str:
        if self.calendar_service is None:
            return f"mock-{uuid.uuid4()}"
        event = self.calendar_service.create_event(
            title="Interview - Candidate & Hiring Manager",
            start=slot["start"],
            end=slot["end"],
            attendees=[candidate, manager],
        )
        event_id = event.get("event_id") if isinstance(event, dict) else None
        if not event_id:
            raise SchedulingServiceError("calendar_provider_missing_event_id")
        return str(event_id)

    def _send_slot_proposal(
        self, candidate_email: str, meeting_id: str, slots: list[dict[str, str]]
    ) -> None:
        body = "\n".join(
            f"{index + 1}. {slot['start']} - {slot['end']}"
            for index, slot in enumerate(slots)
        )
        self._send_email(
            candidate_email,
            "Interview scheduling - choose a time",
            f"Please choose an interview slot:\n{body}\nMeeting ID: {meeting_id}",
        )

    def _send_confirmation(self, meeting: dict[str, str], slot: dict[str, str]) -> None:
        body = f"Your interview is confirmed for {slot['start']} - {slot['end']}."
        self._send_email(meeting["candidate_email"], "Interview confirmed", body)
        self._send_email(meeting["hiring_manager_email"], "Interview confirmed", body)

    def _send_email(self, recipient: str, subject: str, body: str) -> bool:
        if self.email_service is None:
            logger.info("Email is not configured; no email was sent to %s.", recipient)
            return False
        if hasattr(self.email_service, "send"):
            result = self.email_service.send(to=recipient, subject=subject, body=body)
        else:
            result = self.email_service.send_email([recipient], subject, body)
        return result is None or result is True or (
            isinstance(result, dict) and result.get("status") == "sent"
        )

    def _factory(self):
        return self.session_factory or get_session_factory()

    @staticmethod
    def _normalize_email(value: str) -> str:
        return value.strip().casefold()

    @staticmethod
    def _digest(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @classmethod
    def _parse_datetime(cls, value: str) -> datetime:
        return cls._as_utc(datetime.fromisoformat(value))

    @staticmethod
    def _proposal_view(meeting: ScheduledMeeting, reused: bool = False) -> dict[str, Any]:
        return {
            "meeting_id": meeting.meeting_id,
            "slots": list(meeting.proposed_slots or []),
            "status": meeting.status,
            "reused": reused,
        }

    @staticmethod
    def _confirmation_view(meeting: ScheduledMeeting, status: str) -> dict[str, Any]:
        return {
            "status": status,
            "meeting_id": meeting.meeting_id,
            "slot": dict(meeting.confirmed_slot or {}),
            "event_id": meeting.calendar_event_id,
            "calendar_mode": "provider" if meeting.calendar_event_id and not meeting.calendar_event_id.startswith("mock-") else "mock",
        }
