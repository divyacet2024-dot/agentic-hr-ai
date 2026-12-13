"""Phase 5.1 persistence/lifecycle checks using local controlled fixtures only."""
from __future__ import annotations

import hashlib
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.middleware import get_current_user, require_permissions
from auth.models import User
from auth.role_manager import RoleManager
from connectors.audit_logger import ConnectorAuditLogger
from database import Base
from models.candidate_profile import CandidateProfile
from services.candidate_profile_ingestion_service import CandidateProfileIngestionService
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_recruitment_repository import CandidateRecruitmentRepository
from services.candidate_recruitment_service import CandidateRecruitmentService
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_search_service import CandidateSearchService
from services.candidate_shortlist_repository import CandidateShortlistRepository
from services.candidate_shortlist_service import CandidateShortlistService


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def parsed(name: str = "Candidate", **overrides):
    record = {
        "name": name, "email": None, "phone": None,
        "skills": ["python", "fastapi", "sql"], "education": ["BTech"],
        "projects": [], "experience": ["3 years backend development"], "cgpa": 8.0,
        "location": "Bangalore", "resume_extraction_status": "parsed",
        "resume_source": "uploaded_file", "failure_reason": None,
    }
    record.update(overrides)
    return record


class StubParser:
    def __init__(self, paths, responses):
        self.paths, self.responses, self.calls = paths, responses, []

    def _iter_resume_files(self, folder):
        return self.paths

    def _parse_resume_file(self, path, source):
        self.calls.append(path)
        response = self.responses[path]
        if isinstance(response, Exception):
            raise response
        return response


class TestCandidatePoolEndToEnd(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "candidate-pool.sqlite"
        self.engine = create_engine(f"sqlite+pysqlite:///{self.db_path}")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.profiles = CandidateProfileRepository(self.factory)
        self.ingestion = CandidateProfileIngestionService(self.profiles)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def test_existing_resume_folder_skips_duplicate_before_reparsing(self):
        folder = Path(self.temp.name) / "uploads"
        folder.mkdir()
        first, duplicate = folder / "first.pdf", folder / "copy.pdf"
        first.write_bytes(b"same controlled resume")
        duplicate.write_bytes(b"same controlled resume")
        parser = StubParser([first, duplicate], {first: parsed("Folder Candidate"), duplicate: parsed("Ignored")})
        service = CandidateProfileIngestionService(self.profiles, parser)
        result = service.ingest_folder(folder)
        self.assertEqual((result.total_received, result.persisted, result.duplicates), (2, 1, 1))
        self.assertEqual(parser.calls, [first])
        second = service.ingest_folder(folder)
        self.assertEqual((second.persisted, second.duplicates), (0, 2))
        self.assertEqual(parser.calls, [first])

    def test_restart_persistence_search_shortlist_and_recruitment_lifecycle(self):
        imported = self.ingestion.ingest_parsed_records([(digest("resume-a"), parsed("Persisted Candidate"))])
        self.assertEqual(imported.persisted, 1)
        profile_id = self.profiles.list_all()[0].profile_id
        requirements = CandidateRequirementService(self.factory)
        requirement = requirements.create({
            "job_role": "Python Developer", "required_skills": ["python", "fastapi", "sql"],
            "minimum_experience_years": 2, "location": "Bangalore", "requested_count": 5,
        }, created_by="hr-1")
        search = CandidateSearchService(self.profiles).search(requirements.normalize_record(requirement))
        self.assertEqual(search["ranked_candidates"][0]["candidate_id"], profile_id)
        shortlist_repo = CandidateShortlistRepository(self.factory)
        shortlist = CandidateShortlistService(requirements, self.profiles, shortlist_repo)
        shortlist.add(requirement.requirement_id, profile_id, created_by="hr-1")
        recruitment = CandidateRecruitmentService(
            requirements, self.profiles, shortlist_repo, CandidateRecruitmentRepository(self.factory), ConnectorAuditLogger(enabled=True)
        )
        entry = recruitment.add(requirement.requirement_id, profile_id, actor_id="hr-1")
        recruitment.move_to_interview_pending(entry["recruitment_id"], actor_id="hr-1")
        self.engine.dispose()

        reopened_engine = create_engine(f"sqlite+pysqlite:///{self.db_path}")
        reopened_factory = sessionmaker(bind=reopened_engine, expire_on_commit=False)
        reopened_profiles = CandidateProfileRepository(reopened_factory)
        self.assertIsNotNone(reopened_profiles.get(profile_id))
        self.assertEqual(len(CandidateShortlistRepository(reopened_factory).get_by_requirement(requirement.requirement_id)), 1)
        persisted_pipeline = CandidateRecruitmentRepository(reopened_factory).get(entry["recruitment_id"])
        self.assertEqual(persisted_pipeline.status, "interview_pending")
        reopened_engine.dispose()

    def test_large_controlled_batch_is_bounded_and_keeps_valid_profiles_searchable(self):
        records = [(digest(f"resume-{index}"), parsed(f"Candidate {index}")) for index in range(999)]
        records.append((digest("malformed"), parsed(name=None, resume_extraction_status="failed")))
        result = self.ingestion.ingest_parsed_records(records)
        self.assertEqual((result.total_received, result.persisted, len(result.failed_records)), (1000, 999, 1))
        self.assertEqual(len(self.profiles.list_search_ready()), 999)
        repeated = self.ingestion.ingest_parsed_records(records)
        self.assertEqual((repeated.persisted, repeated.duplicates), (0, 999))

    def test_same_email_with_distinct_resume_hashes_remains_separate(self):
        self.ingestion.ingest_parsed_records([
            (digest("first"), parsed("Same Name", email="shared@example.test")),
            (digest("second"), parsed("Same Name", email="shared@example.test")),
        ])
        profiles = self.profiles.list_all()
        self.assertEqual(len(profiles), 2)
        self.assertNotEqual(profiles[0].profile_id, profiles[1].profile_id)
        self.assertNotEqual(profiles[0].resume_sha256, profiles[1].resume_sha256)
        requirements = CandidateRequirementService(self.factory)
        requirement = requirements.create({"job_role": "Python Developer", "required_skills": ["python"]}, created_by="hr-1")
        shortlist_repo = CandidateShortlistRepository(self.factory)
        shortlist = CandidateShortlistService(requirements, self.profiles, shortlist_repo)
        first = shortlist.add(requirement.requirement_id, profiles[0].profile_id, created_by="hr-1")
        second = shortlist.add(requirement.requirement_id, profiles[0].profile_id, created_by="hr-1")
        self.assertEqual(first["shortlist_id"], second["shortlist_id"])
        shortlist.remove(requirement.requirement_id, profiles[0].profile_id, actor_id="hr-1")
        self.assertIsNotNone(self.profiles.get(profiles[0].profile_id))

    def test_rbac_and_metadata_only_import_audit(self):
        roles = RoleManager()
        self.assertTrue(roles.has_permission("admin", "candidate_profiles.manage"))
        self.assertTrue(roles.has_permission("hr_manager", "candidate_profiles.manage"))
        self.assertFalse(roles.has_permission("recruiter", "candidate_profiles.manage"))
        auth = SimpleNamespace(config=SimpleNamespace(auth_enabled=True), has_permission=lambda user, permission: False)
        recruiter = User(user_id="recruiter", email="r@example.test", password_hash="", name="Recruiter", role="recruiter")
        with self.assertRaises(HTTPException):
            require_permissions(["candidate_profiles.manage"])(user=recruiter, service=auth)
        with self.assertRaises(HTTPException):
            get_current_user(credentials=None, service=auth)
        audit = ConnectorAuditLogger(enabled=True)
        audit.log_candidate_profile_import(actor_id="hr-1", source="uploaded_file", total_files=1000,
            processed=999, created=999, updated=0, duplicates=1, failed=0, outcome="success")
        record = audit.get_records()[0]
        self.assertEqual(record["event"], "candidate_profile_import")
        self.assertNotIn("email", record)
        self.assertNotIn("resume", record)
        self.assertNotIn("raw_data", record)

    def test_ingestion_logs_no_resume_contents_when_batch_persistence_fails(self):
        logger = logging.getLogger("candidate-pool-e2e")
        captured = []
        handler = logging.Handler(); handler.emit = lambda record: captured.append(record.getMessage())
        logger.addHandler(handler); logger.setLevel(logging.ERROR)
        try:
            class FailingRepository(CandidateProfileRepository):
                def upsert_many(self, profiles):
                    raise RuntimeError("storage failure")
            service = CandidateProfileIngestionService(FailingRepository(self.factory), logger=logger)
            result = service.ingest_parsed_records([(digest("secret resume content"), parsed("Private Candidate"))])
        finally:
            logger.removeHandler(handler)
        self.assertEqual(result.errors, [{"code": "persistence_error"}])
        self.assertNotIn("Private Candidate", " ".join(captured))
        self.assertNotIn("secret resume content", " ".join(captured))

    def test_import_route_is_registered_and_uses_manage_permission(self):
        from api.candidate_profiles import router
        route = next(item for item in router.routes if getattr(item, "path", "") == "/api/candidate-profiles/import-existing-resumes")
        self.assertEqual(route.methods, {"POST"})
        self.assertTrue(route.dependant.dependencies)
