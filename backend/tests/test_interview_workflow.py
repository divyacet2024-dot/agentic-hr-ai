from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.models import User
from database import Base
from models.candidate_profile import CandidateProfile
from models.candidate_shortlist import CandidateShortlist
from models.hiring_requirement import HiringRequirement
from models.interview import Interview, InterviewAuditLog, InterviewOutbox
from services.calendar_provider import MockCalendarProvider
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository, ShortlistEntryInput
from services.interview_question_generator import InterviewQuestionGenerator
from services.interview_service import InterviewService, InterviewServiceError
from services.token_encryption import TokenCipher


class InterviewQuestionGeneratorTests(unittest.TestCase):
    def test_fallback_has_requested_count_and_resume_specific_question(self):
        questions = InterviewQuestionGenerator().generate(
            job_role="Python Developer",
            required_skills=["Python", "SQL"],
            minimum_experience_years=1,
            candidate_skills=["Python"],
            candidate_projects=["Built a data import tool"],
            candidate_experience=[],
            question_count=6,
        )

        self.assertEqual(len(questions), 6)
        self.assertEqual(sum(question["category"] == "experience" for question in questions), 1)
        self.assertIn("data import tool", questions[-1]["question"])
        self.assertTrue(all(question["time_limit_seconds"] == 180 for question in questions))


class InterviewConsentWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.requirements = CandidateRequirementService(self.factory)
        self.profiles = CandidateProfileRepository(self.factory)
        self.shortlists = CandidateShortlistRepository(self.factory)
        self.requirement = self.requirements.create(
            {"job_role": "Python Developer", "required_skills": ["Python", "SQL"]},
            created_by="hr-1",
        )
        self.candidate = self.profiles.upsert(CandidateProfile(
            source="uploaded_file",
            source_reference="resume-1",
            resume_sha256="a" * 64,
            name="Test Candidate",
            email="candidate@example.test",
            skills=["Python"],
            projects=["Built a data import tool"],
            experience=["One year internship"],
            extraction_status="parsed",
            profile_status="active",
            raw_data={},
        ))
        self.shortlists.add(ShortlistEntryInput(
            requirement_id=self.requirement.requirement_id,
            candidate_profile_id=self.candidate.profile_id,
            created_by="hr-1",
        ))
        self.now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.service = InterviewService(
            self.factory,
            calendar_provider=MockCalendarProvider(),
            clock=lambda: self.now,
            retry_delays=(),
        )

    def tearDown(self):
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_another_round_evaluation_decision_is_persisted(self):
        interview_id = "demo-another-round"
        with self.factory() as session:
            session.add(Interview(
                interview_id=interview_id,
                requirement_id=self.requirement.requirement_id,
                candidate_profile_id=self.candidate.profile_id,
                status="completed",
                scheduled_at=self.now,
                created_by="hr-1",
                report_json={"summary": "Ready for another interview round."},
            ))
            session.commit()

        result = self.service.approve_evaluation(
            interview_id,
            "another_round",
            User("hr-1", "hr@example.test", "", "HR", role="hr_manager"),
        )

        self.assertEqual(result["hr_decision"], "another_round")
        with self.factory() as session:
            interview = session.get(Interview, interview_id)
            self.assertEqual(interview.hr_decision, "another_round")

    def test_approval_sends_consent_before_candidate_can_start(self):
        sent_messages = []

        class Mailer:
            def send_email(self, recipients, subject, body, attachments=None):
                sent_messages.append({"recipients": recipients, "subject": subject})
                return {"status": "sent"}

        self.service.mailer = Mailer()
        key = Fernet.generate_key().decode("ascii")
        with patch.dict(os.environ, {"INTERVIEW_TOKEN_ENCRYPTION_KEY": key}):
            draft = self.service.create_draft(
                requirement_id=self.requirement.requirement_id,
                candidate_profile_id=self.candidate.profile_id,
                scheduled_at=datetime(2027, 1, 4, 4, 30, tzinfo=timezone.utc),
                question_count=6,
                actor=User("hr-1", "hr@example.test", "", "HR", role="hr_manager"),
            )
            approved, consent_message_id = self.service.approve(
                draft["interview_id"],
                User("hr-1", "hr@example.test", "", "HR", role="hr_manager"),
            )

            self.assertEqual(approved["status"], "consent_pending")
            with self.factory() as session:
                interview = session.get(Interview, draft["interview_id"])
                token = TokenCipher("INTERVIEW_TOKEN_ENCRYPTION_KEY").decrypt(interview.token_ciphertext)
                consent_message = session.get(InterviewOutbox, consent_message_id)
                self.assertEqual(consent_message.message_type, "consent")
                self.assertEqual(consent_message.recipient, self.candidate.email)
                self.assertEqual(
                    interview.token_expires_at.replace(tzinfo=timezone.utc),
                    datetime(2027, 1, 6, 4, 30, tzinfo=timezone.utc),
                )
            self.service.deliver_message(consent_message_id)
            self.assertEqual(sent_messages[0]["recipients"], [self.candidate.email])
            self.assertTrue(sent_messages[0]["subject"].startswith("[DEMO]"))
            with self.factory() as session:
                actions = session.query(InterviewAuditLog.action).filter_by(
                    interview_id=draft["interview_id"]
                ).all()
                self.assertIn(("outbound_consent_sent",), actions)

            with self.assertRaises(InterviewServiceError):
                self.service.start_public_interview(token)

            accepted_state, link_message_id = self.service.record_consent(token, True)
            self.assertEqual(accepted_state["status"], "interview_ready")
            with self.factory() as session:
                link_message = session.get(InterviewOutbox, link_message_id)
                self.assertEqual(link_message.message_type, "interview_link")

            started = self.service.start_public_interview(token)
            self.assertEqual(started["status"], "in_progress")
            self.assertEqual(started["question_count"], 6)
            self.assertIsNotNone(started["question"])
            with self.assertRaises(InterviewServiceError):
                self.service.get_report_pdf(draft["interview_id"])
            with self.factory() as session:
                interview = session.get(Interview, draft["interview_id"])
                interview.status = "completed"
                interview.report_json = {
                    "summary": "Strong Python fundamentals",
                    "recommendation": "Proceed to human review",
                    "concerns": [],
                }
                interview.answers_json = [{
                    "question": "How do you compare values like x < y?",
                    "answer": "Use a clear example & explain the result.",
                    "score": 4,
                }]
                session.commit()
            pdf, report_id = self.service.get_report_pdf(draft["interview_id"])
            self.assertEqual(report_id, draft["interview_id"])
            self.assertTrue(pdf.startswith(b"%PDF"))

    def test_interview_draft_requires_thirty_days_notice(self):
        with self.assertRaisesRegex(InterviewServiceError, "interview_requires_30_day_notice"):
            self.service.create_draft(
                requirement_id=self.requirement.requirement_id,
                candidate_profile_id=self.candidate.profile_id,
                scheduled_at=datetime(2026, 12, 2, 4, 30, tzinfo=timezone.utc),
                question_count=6,
                actor=User("hr-1", "hr@example.test", "", "HR", role="hr_manager"),
            )


if __name__ == "__main__":
    unittest.main()
