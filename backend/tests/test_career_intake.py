from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from api.candidate_profiles import InterviewSettingsPayload
from database import Base

from models.candidate_application import CandidateApplication
from models.candidate_profile import CandidateProfile
from services.career_intake_service import CareerIntakeService
from services.career_mailbox_service import CareerMailboxService
from services.candidate_requirement_service import CandidateRequirementService
from services.applicant_tracking_service import ApplicantTrackingService, _is_applicant_alert, _sync_retry_delay_seconds
from services.applicant_import_parser import ImportValidationError
from models.workflow import ApplicantSourceConnector, ApplicantSourceSyncAudit


class StubParser:
    def _parse_resume_file(self, path, source):
        return {
            "name": path.stem.title(),
            "email": "resume@example.test",
            "phone": "+1 555 0100",
            "skills": ["python", "fastapi"],
            "education": ["BTech"],
            "projects": ["Applicant contact: resume@example.test, +1 555 0100"],
            "experience": ["3 years backend development"],
            "cgpa": 8.0,
            "location": "Bangalore",
            "resume_extraction_status": "parsed",
        }


class CapturingMatcher:
    def __init__(self):
        self.candidates = []

    def match_candidate(self, candidate, requirements):
        self.candidates.append(candidate)
        return {
            "score": 88.5,
            "eligible": True,
            "matched_skills": ["python"],
            "missing_skills": [],
            "explanation": "Strong skills match",
        }


class StubMailboxProvider:
    def __init__(self, message):
        self.message = message

    def poll_careers_mailbox(self, handler):
        self.handled = handler(self.message)
        return {"inspected": 1, "handled": int(self.handled), "failed": int(not self.handled)}


class TestCareerIntake(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.storage = Path(self.temp.name) / "intake"
        self.requirements = CandidateRequirementService(self.factory)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def create_job(self, *, title="Python Developer", headcount=2):
        return self.requirements.create(
            {
                "job_role": title,
                "required_skills": ["python"],
                "requested_count": headcount,
                "is_public": True,
                "job_description": "Build Python services.",
            },
            created_by="hr-1",
        )

    def intake(self, matcher=None):
        return CareerIntakeService(
            self.factory,
            parser_service=StubParser(),
            matching_agent=matcher,
            storage_dir=self.storage,
        )

    @staticmethod
    def pdf(content: bytes):
        return b"%PDF-1.7\n" + content

    def enqueue(self, intake, content, *, job_id=None, email=None, public=False, consent=False):
        return intake.enqueue(
            filename="resume.pdf",
            content_type="application/pdf",
            content=self.pdf(content),
            source="career_site" if public else "hr_bulk_upload",
            requirement_id=job_id,
            applicant_name="Applicant" if public else None,
            applicant_email=email,
            public_application=public,
            consent_for_ai=consent,
        )

    def test_public_application_requires_consent_and_an_open_public_job(self):
        job = self.create_job()
        intake = self.intake()
        with self.assertRaisesRegex(ValueError, "applicant_details_and_ai_consent_required"):
            self.enqueue(intake, b"one", job_id=job.requirement_id, email="a@example.test", public=True)

        with self.factory() as session:
            requirement = session.get(type(job), job.requirement_id)
            requirement.is_public = False
            session.commit()
        with self.assertRaisesRegex(ValueError, "job_not_open"):
            self.enqueue(
                intake, b"two", job_id=job.requirement_id, email="a@example.test",
                public=True, consent=True,
            )

    def test_hr_can_publish_and_describe_an_existing_job(self):
        job = self.create_job()
        payload = InterviewSettingsPayload(
            is_public=False,
            job_description="Updated Python role details.",
        )

        updated = self.requirements.update_interview_settings(
            job.requirement_id, payload.model_dump(exclude_unset=True)
        )

        self.assertFalse(updated.is_public)
        self.assertEqual(updated.job_description, "Updated Python role details.")

    def test_application_dedup_uses_resume_hash_and_verified_applicant_id(self):
        job = self.create_job()
        intake = self.intake()
        first = self.enqueue(
            intake, b"first", job_id=job.requirement_id,
            email="Divya@example.test", public=True, consent=True,
        )
        same_email = self.enqueue(
            intake, b"different resume", job_id=job.requirement_id,
            email="divya@EXAMPLE.test", public=True, consent=True,
        )
        same_hash = self.enqueue(
            intake, b"first", job_id=job.requirement_id,
            email="other@example.test", public=True, consent=True,
        )
        self.assertFalse(first["duplicate"])
        self.assertFalse(same_email["duplicate"])
        self.assertTrue(same_hash["duplicate"])
        self.assertNotEqual(first["application_id"], same_email["application_id"])
        self.assertEqual(first["application_id"], same_hash["application_id"])

        verified_first = intake.enqueue(
            filename="resume.pdf",
            content_type="application/pdf",
            content=self.pdf(b"verified first"),
            source="career_site",
            requirement_id=job.requirement_id,
            applicant_name="First Name",
            applicant_email="one@example.test",
            applicant_id="trusted-source-id-1",
            consent_for_ai=True,
            public_application=True,
        )
        verified_duplicate = intake.enqueue(
            filename="resume.pdf",
            content_type="application/pdf",
            content=self.pdf(b"verified second"),
            source="career_site",
            requirement_id=job.requirement_id,
            applicant_name="Second Name",
            applicant_email="two@example.test",
            applicant_id="trusted-source-id-1",
            consent_for_ai=True,
            public_application=True,
        )
        self.assertFalse(verified_first["duplicate"])
        self.assertTrue(verified_duplicate["duplicate"])
        self.assertEqual(verified_first["application_id"], verified_duplicate["application_id"])

        another_job = self.create_job(title="Senior Python Developer")
        across_job = self.enqueue(
            intake, b"different resume", job_id=another_job.requirement_id,
            email="divya@example.test", public=True, consent=True,
        )
        self.assertFalse(across_job["duplicate"])

    def test_pipeline_scores_anonymized_candidate_and_persists_result(self):
        job = self.create_job(headcount=1)
        matcher = CapturingMatcher()
        intake = self.intake(matcher)
        queued = self.enqueue(
            intake, b"resume", job_id=job.requirement_id,
            email="divya@example.test", public=True, consent=True,
        )

        intake.process_application(queued["application_id"])

        with self.factory() as session:
            application = session.get(CandidateApplication, queued["application_id"])
            profile = session.get(CandidateProfile, application.candidate_profile_id)
        self.assertEqual(application.status, "screened")
        self.assertEqual(application.match_score, 88.5)
        self.assertEqual(profile.email, "divya@example.test")
        self.assertEqual(len(matcher.candidates), 1)
        self.assertTrue(matcher.candidates[0]["name"].startswith("Candidate "))
        self.assertNotIn("email", matcher.candidates[0])
        self.assertNotIn("phone", matcher.candidates[0])
        self.assertNotIn("resume@example.test", str(matcher.candidates[0]))
        self.assertNotIn("+1 555 0100", str(matcher.candidates[0]))
        self.assertNotIn("Divya", str(matcher.candidates[0]))
        self.assertNotIn("Applicant", str(matcher.candidates[0]))

    def test_screening_uses_job_applicants_before_wider_pool(self):
        job = self.create_job(headcount=2)
        intake = self.intake()
        applicant = self.enqueue(
            intake, b"job applicant", job_id=job.requirement_id,
            email="applicant@example.test", public=True, consent=True,
        )
        intake.process_application(applicant["application_id"])
        general = self.enqueue(intake, b"general pool candidate")
        intake.process_application(general["application_id"])

        result = intake.screen_requirement(job.requirement_id)

        self.assertEqual(result["qualified_job_applicants"], 1)
        self.assertTrue(result["wider_pool_searched"])
        self.assertEqual(
            [item["screening_scope"] for item in result["ranked_candidates"]],
            ["job_applicant", "wider_talent_pool"],
        )
        self.assertEqual(len({item["candidate_id"] for item in result["ranked_candidates"]}), 2)

        with self.factory() as session:
            session.get(type(job), job.requirement_id).requested_count = 1
            session.commit()
        filled = intake.screen_requirement(job.requirement_id)
        self.assertEqual(filled["qualified_job_applicants"], 1)
        self.assertFalse(filled["wider_pool_searched"])
        self.assertEqual(len(filled["ranked_candidates"]), 1)

    def test_mailbox_attachment_uses_the_same_job_intake_pipeline(self):
        job = self.create_job(headcount=1)
        intake = self.intake()
        provider = StubMailboxProvider({
            "subject": f"[job:{job.requirement_id}] Python Developer",
            "sender_name": "Email Applicant",
            "sender_email": "mail-applicant@example.test",
            "attachments": [{
                "filename": "resume.pdf",
                "content_type": "application/pdf",
                "content": self.pdf(b"mail attachment"),
            }],
        })

        with patch("services.career_mailbox_service.get_session_factory", return_value=self.factory):
            result = CareerMailboxService(intake, provider).poll()

        self.assertEqual(result, {"inspected": 1, "handled": 1, "failed": 0})
        with self.factory() as session:
            application = session.scalar(select(CandidateApplication))
        self.assertEqual(application.source, "email")
        self.assertEqual(application.requirement_id, job.requirement_id)
        self.assertEqual(application.status, "screened")
        self.assertEqual(application.applicant_email, "mail-applicant@example.test")

    def test_source_ingestion_deduplicates_across_sources_and_reports_real_stats(self):
        service = ApplicantTrackingService(self.factory)
        first = service.ingest_record(source="naukri", record={
            "source_reference": "NK-100", "candidate_name": "Applicant One",
            "email": "one@example.test", "job_role": "AI Engineer", "status": "shortlisted",
        }, actor_id="hr-1")
        cross_source_duplicate = service.ingest_record(source="linkedin", record={
            "source_reference": "LI-200", "candidate_name": "Applicant One",
            "email": "ONE@example.test", "job_role": "AI Engineer",
        }, actor_id="hr-1")
        second = service.ingest_record(source="linkedin", record={
            "source_reference": "LI-201", "candidate_name": "Applicant Two",
            "email": "two@example.test", "job_role": "Software Engineer", "status": "hired",
        }, actor_id="hr-1")

        stats = service.stats(role="AI Engineer", source="naukri")
        all_stats = service.stats()

        self.assertFalse(first["duplicate"])
        self.assertTrue(cross_source_duplicate["duplicate"])
        self.assertFalse(second["duplicate"])
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["per_source"], [{"source": "naukri", "label": "Naukri", "count": 1}])
        self.assertEqual(stats["per_role"], [{"role": "AI Engineer", "count": 1}])
        self.assertEqual(len(stats["per_day"]), 1)
        self.assertEqual(stats["per_day"][0]["count"], 1)
        self.assertEqual(all_stats["total"], 2)
        self.assertEqual(all_stats["shortlisted"], 1)
        self.assertEqual(all_stats["hired"], 1)

    def test_import_maps_source_columns_and_persists_profile_fields_idempotently(self):
        service = ApplicantTrackingService(self.factory)
        csv_content = (
            "Candidate,Email Address,Application ID,Role,Phone,Skills,College\n"
            "Mapped Applicant,mapped@example.test,LI-ROW-1,AI Engineer,+1 555 0101,Python;SQL,Example College\n"
        ).encode()
        result = service.import_file(
            source="linkedin", filename="export.csv", content_type="text/csv", content=csv_content,
            mapping={
                "Candidate": "candidate_name", "Email Address": "email",
                "Application ID": "source_reference", "Role": "job_role",
                "Phone": "phone", "Skills": "skills", "College": "college",
            }, actor_id="hr-1",
        )
        duplicate = service.import_file(
            source="linkedin", filename="export.csv", content_type="text/csv", content=csv_content,
            mapping={
                "Candidate": "candidate_name", "Email Address": "email",
                "Application ID": "source_reference", "Role": "job_role",
                "Phone": "phone", "Skills": "skills", "College": "college",
            }, actor_id="hr-1",
        )
        with self.factory() as session:
            application = session.scalar(select(CandidateApplication).where(CandidateApplication.source_reference == "LI-ROW-1"))
            profile = session.get(CandidateProfile, application.candidate_profile_id)
        self.assertEqual(result["created"], 1)
        self.assertEqual(duplicate["duplicates"], 1)
        self.assertIsNotNone(profile)
        self.assertEqual(profile.phone, "+1 555 0101")
        self.assertEqual(profile.raw_data["college"], "Example College")

    def test_source_alert_filter_and_retry_settings(self):
        self.assertTrue(_is_applicant_alert("linkedin", "New application received", "Candidate applied"))
        self.assertFalse(_is_applicant_alert("linkedin", "Weekly job recommendations", "Suggested jobs"))
        with patch.dict("os.environ", {"APPLICANT_SYNC_RETRY_DELAY_SECONDS": "0.5"}):
            self.assertEqual(_sync_retry_delay_seconds(3), 2.0)

    def test_connector_failure_retries_and_records_sync_audit(self):
        class FailingConnector:
            source_id = "email"

            def configured(self):
                return True

            def sync(self):
                raise RuntimeError("mailbox unavailable")

        service = ApplicantTrackingService(self.factory)
        service.connectors["email"] = FailingConnector()
        with patch("services.applicant_tracking_service.awaitable_sleep") as sleep:
            result = service.sync_enabled(actor_id="hr-1", source_ids=["email"])[0]

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["attempts"], 3)
        self.assertEqual(sleep.call_count, 2)
        with self.factory() as session:
            audit = session.scalar(select(ApplicantSourceSyncAudit).where(ApplicantSourceSyncAudit.source_id == "email"))
        self.assertEqual(audit.status, "failed")
        self.assertEqual(audit.attempts, 3)
        self.assertEqual(audit.error_code, "mailbox unavailable")

    def test_unverified_email_does_not_merge_candidates_across_jobs(self):
        first_job = self.create_job()
        second_job = self.create_job(title="Python API Developer")
        intake = self.intake(CapturingMatcher())
        first = self.enqueue(
            intake, b"first resume", job_id=first_job.requirement_id,
            email="shared@example.test", public=True, consent=True,
        )
        second = self.enqueue(
            intake, b"updated resume", job_id=second_job.requirement_id,
            email="SHARED@example.test", public=True, consent=True,
        )
        intake.process_application(first["application_id"])
        intake.process_application(second["application_id"])

        with self.factory() as session:
            profiles = session.scalars(select(CandidateProfile)).all()
            applications = session.scalars(select(CandidateApplication)).all()
        self.assertEqual(len(profiles), 2)
        self.assertEqual(len({item.candidate_profile_id for item in applications}), 2)


if __name__ == "__main__":
    unittest.main()
