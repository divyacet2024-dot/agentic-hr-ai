from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth import auth_service
from database import Base
from models.candidate_application import CandidateApplication
from models.candidate_profile import CandidateProfile
from models.hiring_requirement import HiringRequirement
from models.interview import Interview
from models.scheduled_meeting import ScheduledMeeting
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository, ShortlistEntryInput
from services.career_intake_service import CareerIntakeService
from services.interview_service import InterviewService
from services.scheduling_service import SchedulingService
from services.token_encryption import TokenCipher
from main import app


class _Parser:
    def _parse_resume_file(self, path, source):
        return {
            "resume_extraction_status": "parsed",
            "name": "E2E Candidate",
            "email": "candidate@example.test",
            "skills": ["Python", "Machine Learning", "TensorFlow"],
            "education": ["B.Tech Computer Science"],
            "projects": ["Built an AI model deployment pipeline"],
            "experience": ["Three years as a machine learning engineer"],
            "location": "Bangalore",
            "cgpa": 8.2,
        }


class _Matcher:
    def match_candidate(self, candidate, requirements):
        return {
            "score": 88.0,
            "eligible": True,
            "matched_skills": ["Python", "Machine Learning"],
            "missing_skills": [],
            "explanation": "Resume meets the role's core requirements.",
        }


class _Calendar:
    def __init__(self):
        self.created = 0
        self.cancelled = []

    def get_availability(self, manager_email, days=7):
        return {"slots": [
            {"start": "2026-12-03T10:00:00+05:30", "end": "2026-12-03T11:00:00+05:30"},
            {"start": "2026-12-04T10:00:00+05:30", "end": "2026-12-04T11:00:00+05:30"},
            {"start": "2026-12-07T10:00:00+05:30", "end": "2026-12-07T11:00:00+05:30"},
        ]}

    def create_event(self, **kwargs):
        self.created += 1
        return {"event_id": f"mock-calendar-{self.created}"}

    def cancel_event(self, event_id):
        self.cancelled.append(event_id)


class _Email:
    def __init__(self):
        self.sent = []

    def send_email(self, to, subject, body, attachments=None):
        self.sent.append({"to": to, "subject": subject})
        return {"status": "sent"}


class ApplicationToConfirmedMeetingE2ETest(unittest.TestCase):
    def test_apply_interview_evaluation_approval_and_confirmed_slot(self):
        engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        temporary = tempfile.TemporaryDirectory()
        try:
            managers = auth_service.list_users()
            manager = next(
                (user for user in managers if user.role in {"admin", "hr_manager"} and user.is_active),
                None,
            )
            if manager is None:
                manager = auth_service.create_user(
                    email=f"e2e-{os.getpid()}@example.test",
                    password="temporary-test-password",
                    name="E2E HR Manager",
                    role="hr_manager",
                )
            clock = [datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)]
            intake = CareerIntakeService(
                factory,
                parser_service=_Parser(),
                matching_agent=_Matcher(),
                storage_dir=Path(temporary.name) / "resumes",
            )
            with patch("api.careers.get_session_factory", return_value=factory), \
                    patch("api.careers.CareerIntakeService", return_value=intake), \
                    patch("services.career_intake_service.ParserService", _Parser), \
                    patch("services.career_intake_service.MatchingAgent", _Matcher):
                with TestClient(app) as client:
                    response = client.post(
                        "/api/careers/apply",
                        data={
                            "name": "E2E Candidate",
                            "email": "candidate@example.test",
                            "job_slug": "ai-engineer",
                            "consent": "true",
                        },
                        files={"resume": ("candidate.pdf", b"%PDF-1.4 deterministic E2E resume", "application/pdf")},
                    )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["status"], "success")
                application_id = response.json()["application_id"]

            with factory() as session:
                saved_application = session.get(CandidateApplication, application_id)
                self.assertEqual(saved_application.status, "screened")
                self.assertEqual(saved_application.match_score, 88.0)
                candidate_id = saved_application.candidate_profile_id
                requirement = session.get(HiringRequirement, saved_application.requirement_id)
                self.assertIsNotNone(session.get(CandidateProfile, candidate_id))
            requirement = CandidateRequirementService(factory).update_interview_settings(
                requirement.requirement_id,
                {"hiring_manager_id": manager.user_id},
            )

            shortlist = CandidateShortlistRepository(factory)
            shortlist.add(ShortlistEntryInput(
                requirement_id=requirement.requirement_id,
                candidate_profile_id=candidate_id,
                created_by=manager.user_id,
            ))
            email = _Email()
            key = Fernet.generate_key().decode("ascii")
            with patch.dict(os.environ, {"INTERVIEW_TOKEN_ENCRYPTION_KEY": key}):
                interview_service = InterviewService(
                    factory,
                    clock=lambda: clock[0],
                    retry_delays=(),
                    mailer=email,
                )
                draft = interview_service.create_draft(
                    requirement_id=requirement.requirement_id,
                    candidate_profile_id=candidate_id,
                    scheduled_at=datetime(2027, 1, 4, 4, 30, tzinfo=timezone.utc),
                    question_count=6,
                    actor=manager,
                )
                approved_for_interview, consent_id = interview_service.approve(
                    draft["interview_id"], manager
                )
                interview_service.deliver_message(consent_id)
                with factory() as session:
                    interview = session.get(Interview, draft["interview_id"])
                    token = TokenCipher("INTERVIEW_TOKEN_ENCRYPTION_KEY").decrypt(interview.token_ciphertext)
                interview_service.record_consent(token, True)
                started = interview_service.start_public_interview(token)
                self.assertEqual(started["status"], "in_progress")
                state = started
                while state["status"] != "completed":
                    question = state["question"]
                    clock[0] += timedelta(seconds=30)
                    state, report_messages = interview_service.submit_answer(
                        token,
                        question["question_id"],
                        "I used Python and machine learning to build, test, and deploy a project.",
                    )
                with factory() as session:
                    completed = session.get(Interview, draft["interview_id"])
                    self.assertIn("overall_score", completed.report_json)
                    self.assertEqual(completed.hr_decision, "pending")

                evaluation = interview_service.approve_evaluation(
                    draft["interview_id"],
                    "approve",
                    manager,
                    "Reviewed the first-round report; proceed to a live interview.",
                )
                self.assertEqual(evaluation["hr_decision"], "approved")

                calendar = _Calendar()
                scheduling = SchedulingService(
                    email_service=email,
                    calendar_service=calendar,
                    session_factory=factory,
                    clock=lambda: clock[0],
                )
                proposal = scheduling.propose_slots(
                    draft["interview_id"], manager.email, "candidate@example.test"
                )
                repeated_proposal = SchedulingService(
                    email_service=email,
                    calendar_service=calendar,
                    session_factory=factory,
                    clock=lambda: clock[0],
                ).propose_slots(
                    draft["interview_id"], manager.email, "candidate@example.test"
                )
                self.assertEqual(proposal["meeting_id"], repeated_proposal["meeting_id"])
                self.assertTrue(repeated_proposal["reused"])
                confirmation = scheduling.confirm_slot(proposal["meeting_id"], 0)
                replay = scheduling.confirm_slot(proposal["meeting_id"], 0)
                self.assertEqual(confirmation["status"], "confirmed")
                self.assertEqual(replay["status"], "already_confirmed")
                self.assertEqual(calendar.created, 1)
                with factory() as session:
                    meeting = session.get(ScheduledMeeting, proposal["meeting_id"])
                    self.assertEqual(meeting.status, "confirmed")
                    self.assertIsNotNone(meeting.confirmation_key)
                self.assertEqual(approved_for_interview["status"], "consent_pending")
                print(
                    "E2E_RESULT "
                    f"application={saved_application.status} score={saved_application.match_score:.1f} "
                    f"interview={completed.status} score_0_10={completed.report_json['overall_score']} "
                    f"hr_decision={evaluation['hr_decision']} proposal={proposal['status']} "
                    f"confirmed={confirmation['status']} calendar_event={confirmation['event_id']} "
                    f"calendar_calls={calendar.created}"
                )
        finally:
            temporary.cleanup()
            Base.metadata.drop_all(engine)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
