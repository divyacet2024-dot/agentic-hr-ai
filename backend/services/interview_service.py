"""Persistent interview lifecycle, candidate consent, and HR reporting."""
from __future__ import annotations

import hashlib
import html
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Any, Callable, Iterable
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import auth_service
from auth.models import User
from database import get_session_factory
from mcp.providers.email import email_provider
from models.candidate_profile import CandidateProfile
from models.candidate_shortlist import CandidateShortlist
from models.hiring_requirement import HiringRequirement
from models.interview import (
    Interview,
    InterviewAuditLog,
    InterviewCalendarEvent,
    InterviewOutbox,
)
from services.calendar_provider import CalendarProvider, get_calendar_provider
from services.interview_ai_service import InterviewAIService
from services.interview_question_generator import InterviewQuestionGenerator
from services.token_encryption import TokenCipher

logger = logging.getLogger(__name__)


class InterviewServiceError(RuntimeError):
    """Expected interview workflow or state error."""


class InterviewAIError(RuntimeError):
    """Interview question generation or evaluation error."""


class InterviewService:
    """Single persisted interview system with stateless AI assistance."""

    QUESTION_SECONDS = 180
    INTERVIEW_TOKEN_HOURS = 48
    MIN_CANDIDATE_PREPARATION_DAYS = 30

    def __init__(
        self,
        factory=None,
        llm=None,
        *,
        calendar_provider: CalendarProvider | None = None,
        clock: Callable[[], datetime] | None = None,
        retry_delays: Iterable[float] = (0.25, 1.0, 3.0),
        ai_service: InterviewAIService | None = None,
        mailer=email_provider,
    ) -> None:
        self.session_factory = factory or get_session_factory()
        self.llm = llm
        self.calendar_provider = calendar_provider or get_calendar_provider()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.retry_delays = tuple(max(0.0, float(delay)) for delay in retry_delays)
        self.ai_service = ai_service or InterviewAIService(
            question_generator=InterviewQuestionGenerator(client=llm)
        )
        self.mailer = mailer

    def create_draft(
        self,
        *,
        requirement_id: str,
        candidate_profile_id: str,
        scheduled_at: datetime,
        question_count: int | None,
        actor: User,
    ) -> dict[str, Any]:
        scheduled = self._as_utc(scheduled_at)
        with self.session_factory() as session:
            requirement = session.get(HiringRequirement, requirement_id)
            if requirement is None:
                raise InterviewServiceError("requirement_not_found")
            candidate = session.get(CandidateProfile, candidate_profile_id)
            if candidate is None:
                raise InterviewServiceError("candidate_profile_not_found")
            shortlisted = session.scalar(select(CandidateShortlist).where(
                CandidateShortlist.requirement_id == requirement_id,
                CandidateShortlist.candidate_profile_id == candidate_profile_id,
                CandidateShortlist.status == "shortlisted",
            ))
            if shortlisted is None:
                raise InterviewServiceError("candidate_not_shortlisted")
            now = self._now()
            if scheduled <= now:
                raise InterviewServiceError("interview_time_must_be_future")
            if scheduled < now + timedelta(days=self.MIN_CANDIDATE_PREPARATION_DAYS):
                raise InterviewServiceError("interview_requires_30_day_notice")
            count = question_count or requirement.interview_question_count or 6
            if not 3 <= count <= 12:
                raise InterviewServiceError("question_count_out_of_range")
            self._validate_slot(requirement, scheduled)
            questions = self.ai_service.generate_questions(
                job_role=requirement.job_role or "the role",
                required_skills=list(requirement.required_skills or []),
                minimum_experience_years=requirement.minimum_experience_years,
                candidate_skills=list(candidate.skills or []),
                candidate_projects=list(candidate.projects or []),
                candidate_experience=list(candidate.experience or []),
                question_count=count,
            )
            interview = Interview(
                requirement_id=requirement_id,
                candidate_profile_id=candidate_profile_id,
                status="questions_pending_review",
                question_count=count,
                questions_json=questions,
                answers_json=[],
                report_json={},
                consent_status="pending",
                scheduled_at=scheduled,
                created_by=actor.user_id,
            )
            session.add(interview)
            session.flush()
            self._audit(session, interview.interview_id, "draft_created", actor.user_id)
            session.commit()
            return self._interview_view(interview, candidate, requirement)

    def list_for_requirement(self, requirement_id: str) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            records = session.execute(
                select(Interview, CandidateProfile, HiringRequirement)
                .join(CandidateProfile, CandidateProfile.profile_id == Interview.candidate_profile_id)
                .join(HiringRequirement, HiringRequirement.requirement_id == Interview.requirement_id)
                .where(Interview.requirement_id == requirement_id)
                .order_by(Interview.created_at.desc())
            ).all()
            return [
                self._interview_view(interview, candidate, requirement)
                for interview, candidate, requirement in records
            ]

    def get_hr_interview(self, interview_id: str) -> dict[str, Any]:
        with self.session_factory() as session:
            interview = session.get(Interview, interview_id)
            if interview is None:
                raise InterviewServiceError("interview_not_found")
            return self._interview_view(
                interview,
                session.get(CandidateProfile, interview.candidate_profile_id),
                session.get(HiringRequirement, interview.requirement_id),
            )

    def get_report_pdf(self, interview_id: str) -> tuple[bytes, str]:
        with self.session_factory() as session:
            interview = session.get(Interview, interview_id)
            if interview is None:
                raise InterviewServiceError("interview_not_found")
            if interview.status != "completed" or not interview.report_json:
                raise InterviewServiceError("report_not_available")
            candidate = session.get(CandidateProfile, interview.candidate_profile_id)
            requirement = session.get(HiringRequirement, interview.requirement_id)
            report = dict(interview.report_json)
            answers = list(interview.answers_json or [])

        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        except ImportError as exc:
            raise InterviewServiceError("report_generation_unavailable") from exc

        output = BytesIO()
        document = SimpleDocTemplate(output, pagesize=letter)
        styles = getSampleStyleSheet()
        story = [
            Paragraph("AI-Assisted First-Round Interview Report", styles["Title"]),
            Spacer(1, 12),
            Paragraph(f"Candidate: {html.escape((candidate.name if candidate else None) or 'Candidate')}", styles["BodyText"]),
            Paragraph(f"Role: {html.escape((requirement.job_role if requirement else None) or 'Role')}", styles["BodyText"]),
            Paragraph(
                f"Overall score: {html.escape(str(report.get('overall_score', 'Not scored')))} / 10",
                styles["BodyText"],
            ),
            Paragraph("Hiring decision: Pending human review", styles["Heading2"]),
            Paragraph(html.escape(str(report.get("summary") or "Interview completed.")), styles["BodyText"]),
        ]
        for category, result in (report.get("scores") or {}).items():
            if isinstance(result, dict):
                story.append(Paragraph(
                    f"{html.escape(str(category).replace('_', ' ').title())}: "
                    f"{html.escape(str(result.get('score', 'N/A')))} / 10",
                    styles["BodyText"],
                ))
        for heading, key in (("Strengths", "strengths"), ("Areas for review", "concerns")):
            items = report.get(key) or []
            if items:
                story.append(Paragraph(heading, styles["Heading2"]))
                story.extend(Paragraph(html.escape(str(item)), styles["BodyText"]) for item in items)
        for answer in answers:
            story.extend([
                Spacer(1, 8),
                Paragraph(html.escape(str(answer.get("question") or "Question")), styles["Heading3"]),
                Paragraph(html.escape(str(answer.get("answer") or "(No answer provided)")), styles["BodyText"]),
            ])
        document.build(story)
        return output.getvalue(), interview_id

    def approve_evaluation(
        self,
        interview_id: str,
        decision: str,
        actor: User,
        note: str | None = None,
    ) -> dict[str, Any]:
        if decision not in {"approve", "reject", "another_round"}:
            raise InterviewServiceError("invalid_evaluation_decision")
        if note is not None and (not isinstance(note, str) or len(note) > 2000):
            raise InterviewServiceError("invalid_decision_note")
        with self.session_factory() as session:
            interview = session.get(Interview, interview_id)
            if interview is None:
                raise InterviewServiceError("interview_not_found")
            if interview.status != "completed" or not interview.report_json:
                raise InterviewServiceError("evaluation_not_ready")
            if interview.hr_decision != "pending":
                raise InterviewServiceError("evaluation_already_decided")
            interview.hr_decision = {
                "approve": "approved",
                "reject": "rejected",
                "another_round": "another_round",
            }[decision]
            interview.hr_decision_note = note.strip() if note else None
            interview.hr_decided_by = actor.user_id
            interview.hr_decided_at = self._now()
            self._audit(
                session,
                interview_id,
                f"evaluation_{interview.hr_decision}",
                actor.user_id,
                details={"note": interview.hr_decision_note or ""},
            )
            session.commit()
            return self._interview_view(
                interview,
                session.get(CandidateProfile, interview.candidate_profile_id),
                session.get(HiringRequirement, interview.requirement_id),
            )

    def update_questions(
        self, interview_id: str, questions: list[dict[str, Any]], actor: User
    ) -> dict[str, Any]:
        if not isinstance(questions, list):
            raise InterviewServiceError("questions_must_be_a_list")
        with self.session_factory() as session:
            interview = session.get(Interview, interview_id)
            if interview is None:
                raise InterviewServiceError("interview_not_found")
            if interview.status != "questions_pending_review":
                raise InterviewServiceError("questions_are_locked")
            if len(questions) != interview.question_count:
                raise InterviewServiceError("question_count_mismatch")
            cleaned = []
            for index, item in enumerate(questions):
                if not isinstance(item, dict):
                    raise InterviewServiceError("invalid_interview_question")
                text = item.get("question")
                if not isinstance(text, str) or not text.strip() or len(text) > 2000:
                    raise InterviewServiceError("invalid_interview_question")
                category = item.get("category", "experience" if index == len(questions) - 1 else "skill")
                if category not in {"skill", "experience"}:
                    raise InterviewServiceError("invalid_interview_question")
                cleaned.append({
                    "question_id": str(item.get("question_id") or f"q{index + 1}"),
                    "category": category,
                    "skill": str(item.get("skill") or "")[:120],
                    "question": text.strip(),
                    "difficulty": item.get("difficulty", "beginner"),
                    "time_limit_seconds": self.QUESTION_SECONDS,
                })
            interview.questions_json = cleaned
            self._audit(session, interview_id, "questions_updated", actor.user_id)
            session.commit()
            return {"interview_id": interview_id, "questions": cleaned, "status": interview.status}

    def approve(self, interview_id: str, actor: User) -> tuple[dict[str, Any], str]:
        cipher = TokenCipher("INTERVIEW_TOKEN_ENCRYPTION_KEY")
        with self.session_factory() as session:
            interview = session.get(Interview, interview_id)
            if interview is None:
                raise InterviewServiceError("interview_not_found")
            if interview.status != "questions_pending_review":
                raise InterviewServiceError("interview_not_awaiting_approval")
            candidate = session.get(CandidateProfile, interview.candidate_profile_id)
            requirement = session.get(HiringRequirement, interview.requirement_id)
            if candidate is None or not candidate.email:
                raise InterviewServiceError("candidate_email_required")
            if requirement is None:
                raise InterviewServiceError("requirement_not_found")

            manager = auth_service.get_user(requirement.hiring_manager_id) if requirement.hiring_manager_id else None
            event_result = self.calendar_provider.schedule(
                interview=interview,
                job_title=requirement.job_role or "Interview",
                candidate_name=candidate.name or "Candidate",
                manager=manager,
                session_factory=self.session_factory,
            )
            ends_at = interview.scheduled_at + timedelta(minutes=30)
            session.add(InterviewCalendarEvent(
                interview_id=interview.interview_id,
                provider=event_result.provider,
                external_event_id=event_result.external_event_id,
                manager_user_id=manager.user_id if manager else None,
                starts_at=interview.scheduled_at,
                ends_at=ends_at,
                meeting_link=event_result.meeting_link,
            ))
            token = os.urandom(32).hex()
            interview.token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            interview.token_ciphertext = cipher.encrypt(token)
            interview.token_expires_at = max(
                self._now() + timedelta(hours=self.INTERVIEW_TOKEN_HOURS),
                self._as_utc(interview.scheduled_at) + timedelta(hours=self.INTERVIEW_TOKEN_HOURS),
            )
            interview.meeting_link = event_result.meeting_link
            interview.status = "consent_pending"
            message = self._queue_message(
                session,
                interview,
                message_type="consent",
                recipient=candidate.email,
                idempotency_key=f"{interview.interview_id}:consent",
            )
            self._audit(session, interview_id, "approved_consent_requested", actor.user_id, candidate.email)
            session.commit()
            return self._interview_view(interview, candidate, requirement), message.message_id

    def deliver_message(self, message_id: str) -> None:
        for attempt in range(len(self.retry_delays) + 1):
            with self.session_factory() as session:
                message = session.get(InterviewOutbox, message_id)
                if message is None or message.status == "sent":
                    return
                interview = session.get(Interview, message.interview_id)
                if interview is None:
                    raise InterviewServiceError("interview_not_found")
                message.attempts += 1
                session.commit()
                recipient = message.recipient
                message_type = message.message_type
                token = (
                    TokenCipher("INTERVIEW_TOKEN_ENCRYPTION_KEY").decrypt(interview.token_ciphertext)
                    if interview.token_ciphertext else None
                )
                requirement = session.get(HiringRequirement, interview.requirement_id)
                job_title = requirement.job_role if requirement else "the role"

            subject, body, attachments = self._message_content(
                message_type, token, interview.interview_id, job_title
            )
            if recipient.casefold().endswith("@example.test") and not subject.startswith("[DEMO]"):
                subject = f"[DEMO] {subject}"
            if message_type == "report":
                pdf, report_id = self.get_report_pdf(interview.interview_id)
                attachments = [(f"interview-{report_id}.pdf", pdf, "application/pdf")]
            try:
                result = self.mailer.send_email([recipient], subject, body, attachments=attachments)
                delivered = result.get("status") == "sent"
                error = None if delivered else "email_provider_not_configured"
            except Exception:
                logger.exception("Interview outbox delivery failed.")
                delivered = False
                error = "email_delivery_failed"

            with self.session_factory() as session:
                message = session.get(InterviewOutbox, message_id)
                if message is None:
                    return
                if delivered:
                    message.status = "sent"
                    message.sent_at = self._now()
                    message.last_error = None
                else:
                    message.status = "pending" if attempt < len(self.retry_delays) else "failed"
                    message.last_error = error
                self._audit(
                    session,
                    interview.interview_id,
                    f"outbound_{message_type}_{'sent' if delivered else 'failed'}",
                    details={
                        "message_id": message_id,
                        "attempt": attempt + 1,
                        "status": "sent" if delivered else "failed",
                    },
                )
                session.commit()
            if delivered or attempt >= len(self.retry_delays):
                return
            time.sleep(self.retry_delays[attempt])

    def public_state(self, token: str) -> dict[str, Any]:
        with self.session_factory() as session:
            interview = self._get_by_token(session, token)
            candidate = session.get(CandidateProfile, interview.candidate_profile_id)
            requirement = session.get(HiringRequirement, interview.requirement_id)
            questions = list(interview.questions_json or [])
            index = interview.current_question_index
            question = questions[index] if interview.status == "in_progress" and index < len(questions) else None
            return {
                "interview_id": interview.interview_id,
                "candidate_name": candidate.name if candidate else "Candidate",
                "job_title": requirement.job_role if requirement else "Role",
                "status": interview.status,
                "consent_status": interview.consent_status,
                "question": question,
                "progress": f"{min(index + 1, len(questions))}/{len(questions)}" if question else "",
                "question_count": interview.question_count,
            }

    def record_consent(self, token: str, accepted: bool) -> tuple[dict[str, Any], str | None]:
        with self.session_factory() as session:
            interview = self._get_by_token(session, token)
            if interview.status != "consent_pending" or interview.consent_status != "pending":
                raise InterviewServiceError("consent_is_no_longer_pending")
            interview.consent_status = "accepted" if accepted else "declined"
            interview.consent_at = self._now()
            message_id = None
            if accepted:
                interview.status = "interview_ready"
                candidate = session.get(CandidateProfile, interview.candidate_profile_id)
                if candidate is None or not candidate.email:
                    raise InterviewServiceError("candidate_email_required")
                message = self._queue_message(
                    session,
                    interview,
                    message_type="interview_link",
                    recipient=candidate.email,
                    idempotency_key=f"{interview.interview_id}:interview_link",
                )
                message_id = message.message_id
            else:
                interview.status = "consent_declined"
            self._audit(session, interview.interview_id, "candidate_consent_recorded", details={"accepted": accepted})
            session.commit()
            return self.public_state(token), message_id

    def start_public_interview(self, token: str) -> dict[str, Any]:
        with self.session_factory() as session:
            interview = self._get_by_token(session, token)
            if interview.consent_status != "accepted":
                raise InterviewServiceError("candidate_consent_required")
            if interview.status != "interview_ready":
                raise InterviewServiceError("interview_not_available")
            interview.status = "in_progress"
            interview.current_question_started_at = self._now()
            self._audit(session, interview.interview_id, "interview_started")
            session.commit()
            return self.public_state(token)

    def submit_answer(
        self,
        token: str,
        question_id: str,
        answer: str,
        *,
        timed_out: bool = False,
    ) -> tuple[dict[str, Any], list[str]]:
        with self.session_factory() as session:
            interview = self._get_by_token(session, token)
            if interview.consent_status != "accepted":
                raise InterviewServiceError("candidate_consent_required")
            if interview.status != "in_progress":
                raise InterviewServiceError("interview_not_in_progress")
            questions = list(interview.questions_json or [])
            index = interview.current_question_index
            if index >= len(questions):
                raise InterviewServiceError("report_not_available")
            question = questions[index]
            if question.get("question_id") != question_id:
                raise InterviewServiceError("question_out_of_sequence")
            if interview.current_question_started_at:
                elapsed = (self._now() - self._as_utc(interview.current_question_started_at)).total_seconds()
                if elapsed > self.QUESTION_SECONDS and not timed_out:
                    raise InterviewServiceError("question_time_expired")
                if timed_out and elapsed < self.QUESTION_SECONDS:
                    raise InterviewServiceError("question_time_not_expired")
            cleaned_answer = "" if timed_out else answer.strip()
            answers = list(interview.answers_json or [])
            answers.append({
                "question_id": question["question_id"],
                "question": question["question"],
                "answer": cleaned_answer,
                "timed_out": bool(timed_out),
                "submitted_at": self._now().isoformat(),
            })
            interview.answers_json = answers
            interview.current_question_index += 1
            message_ids: list[str] = []
            if interview.current_question_index >= len(questions):
                requirement = session.get(HiringRequirement, interview.requirement_id)
                candidate = session.get(CandidateProfile, interview.candidate_profile_id)
                try:
                    report = self.ai_service.evaluate_answers(
                        questions=questions,
                        answers=answers,
                        required_skills=list(requirement.required_skills or []) if requirement else [],
                        candidate_skills=list(candidate.skills or []) if candidate else [],
                        job_role=requirement.job_role if requirement else "the role",
                    )
                except Exception as exc:
                    raise InterviewAIError("interview_evaluation_failed") from exc
                report["summary"] = (
                    f"Interview completed with {len(answers)} recorded responses. "
                    "A human reviewer must make the hiring decision."
                )
                interview.report_json = report
                interview.status = "completed"
                recipients = self._report_recipients(requirement, interview.created_by)
                for recipient in recipients:
                    message = self._queue_message(
                        session,
                        interview,
                        message_type="report",
                        recipient=recipient,
                        idempotency_key=f"{interview.interview_id}:report:{recipient.casefold()}",
                    )
                    message_ids.append(message.message_id)
                self._audit(session, interview.interview_id, "interview_completed")
            else:
                interview.current_question_started_at = self._now()
                self._audit(session, interview.interview_id, "answer_recorded")
            session.commit()
            return self.public_state(token), message_ids

    @staticmethod
    def _message_content(
        message_type: str,
        token: str | None,
        interview_id: str,
        job_title: str,
    ) -> tuple[str, str, list[tuple[str, bytes, str]]]:
        frontend = os.getenv("FRONTEND_BASE_URL", "http://localhost:3001").rstrip("/")
        if message_type in {"consent", "interview_link"} and token:
            url = f"{frontend}/interview/{token}"
            if message_type == "consent":
                return (
                    f"Consent requested: first-round interview for {job_title}",
                    f"Please review the AI-assisted interview consent information and respond here: {url}",
                    [],
                )
            return (
                f"Your first-round interview: {job_title}",
                f"You have consented to the interview. Start your interview here: {url}",
                [],
            )
        return (
            f"First-round interview report: {job_title}",
            "The AI-assisted interview report is attached for authorized human review.",
            [],
        )

    def _report_recipients(self, requirement: HiringRequirement | None, creator_id: str) -> list[str]:
        if requirement is None:
            return []
        authorized = validate_report_recipients(
            list(requirement.report_recipients or []),
            manager_id=requirement.hiring_manager_id,
            creator_id=creator_id,
        )
        if authorized:
            return authorized
        fallback = os.getenv("HR_REPORT_EMAIL", "").strip()
        return [fallback] if fallback else []

    @staticmethod
    def _queue_message(
        session: Session,
        interview: Interview,
        *,
        message_type: str,
        recipient: str,
        idempotency_key: str,
    ) -> InterviewOutbox:
        existing = session.scalar(select(InterviewOutbox).where(
            InterviewOutbox.idempotency_key == idempotency_key
        ))
        if existing:
            return existing
        message = InterviewOutbox(
            interview_id=interview.interview_id,
            idempotency_key=idempotency_key,
            message_type=message_type,
            recipient=recipient,
            status="pending",
        )
        session.add(message)
        session.flush()
        return message

    def _get_by_token(self, session: Session, token: str) -> Interview:
        if not token:
            raise InterviewServiceError("interview_not_found")
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        interview = session.scalar(select(Interview).where(Interview.token_hash == digest))
        if interview is None:
            raise InterviewServiceError("interview_not_found")
        expires = interview.token_expires_at
        if expires is None or self._as_utc(expires) <= self._now():
            raise InterviewServiceError("interview_link_expired")
        return interview

    def _validate_slot(self, requirement: HiringRequirement, scheduled_at: datetime) -> None:
        try:
            zone = ZoneInfo(requirement.timezone or "Asia/Kolkata")
            start = datetime.strptime(requirement.working_hours_start, "%H:%M").time()
            end = datetime.strptime(requirement.working_hours_end, "%H:%M").time()
        except (ValueError, KeyError) as exc:
            raise InterviewServiceError("invalid_job_schedule_settings") from exc
        local = scheduled_at.astimezone(zone)
        local_start = local.time().replace(tzinfo=None)
        local_end = (local + timedelta(minutes=30)).time().replace(tzinfo=None)
        if local.weekday() >= 5 or local_start < start or local_end > end:
            raise InterviewServiceError("interview_outside_working_hours")

    def _now(self) -> datetime:
        return self._as_utc(self.clock())

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _audit(
        session: Session,
        interview_id: str,
        action: str,
        actor_user_id: str | None = None,
        recipient: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        session.add(InterviewAuditLog(
            interview_id=interview_id,
            actor_user_id=actor_user_id,
            action=action,
            recipient=recipient,
            details_json=details or {},
        ))

    @staticmethod
    def _interview_view(
        interview: Interview,
        candidate: CandidateProfile | None = None,
        requirement: HiringRequirement | None = None,
    ) -> dict[str, Any]:
        return {
            "interview_id": interview.interview_id,
            "requirement_id": interview.requirement_id,
            "candidate_profile_id": interview.candidate_profile_id,
            "candidate_name": candidate.name if candidate else None,
            "job_title": requirement.job_role if requirement else None,
            "status": interview.status,
            "consent_status": interview.consent_status,
            "scheduled_at": interview.scheduled_at,
            "meeting_link": interview.meeting_link,
            "question_count": interview.question_count,
            "questions": list(interview.questions_json or []),
            "answers": list(interview.answers_json or []),
            "report": dict(interview.report_json or {}),
            "hr_decision": interview.hr_decision,
            "hr_decision_note": interview.hr_decision_note,
        }


def validate_report_recipients(
    recipients: list[str] | None,
    *,
    manager_id: str | None = None,
    creator_id: str | None = None,
) -> list[str]:
    """Resolve report recipients to active, authorized HR accounts."""
    authorized = {
        user.email.strip().casefold()
        for user in auth_service.list_users()
        if user.is_active and user.role in {"admin", "hr_manager"}
    }
    defaults = []
    for user_id in (manager_id, creator_id):
        user = auth_service.get_user(user_id) if user_id else None
        if user and user.is_active and user.role in {"admin", "hr_manager"}:
            defaults.append(user.email.strip().casefold())
    requested = []
    for recipient in recipients or []:
        if not isinstance(recipient, str) or "@" not in recipient:
            raise InterviewServiceError("invalid_report_recipient")
        normalized = recipient.strip().casefold()
        if normalized not in authorized:
            raise InterviewServiceError("report_recipient_must_be_authorized_hr")
        requested.append(normalized)
    if requested:
        return list(dict.fromkeys(requested))
    return list(dict.fromkeys(defaults))
