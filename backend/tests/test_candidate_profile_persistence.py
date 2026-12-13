"""Focused in-memory tests for Phase 4.2A candidate-profile persistence."""
from __future__ import annotations

import hashlib
import logging
import sys
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base
from models.candidate_profile import CandidateProfile
from services.candidate_profile_ingestion_service import CandidateProfileIngestionService
from services.candidate_profile_repository import CandidateProfileRepository


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def parsed(name="Test Candidate", **overrides):
    result = {
        "name": name, "email": "candidate@example.test", "phone": None,
        "skills": ["python"], "education": [], "projects": [], "experience": [], "cgpa": None,
        "resume_extraction_status": "parsed", "resume_source": "uploaded_file", "failure_reason": None,
    }
    result.update(overrides)
    return result


class StubParser:
    def __init__(self, paths, output):
        self.paths = paths
        self.output = output

    def _iter_resume_files(self, folder):
        return self.paths

    def _parse_resume_file(self, path, source):
        value = self.output[path]
        if isinstance(value, Exception):
            raise value
        return value


class FailingRepository(CandidateProfileRepository):
    def upsert_many(self, profiles):
        raise RuntimeError("storage failure")


class TestCandidateProfilePersistence(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.repository = CandidateProfileRepository(sessionmaker(bind=self.engine, expire_on_commit=False))
        self.service = CandidateProfileIngestionService(self.repository)

    def tearDown(self):
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_one_valid_resume_becomes_profile_and_preserves_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resume.pdf"
            path.write_bytes(b"controlled test resume")
            service = CandidateProfileIngestionService(
                self.repository, StubParser([path], {path: parsed("Test Candidate", raw_marker="evidence")}),
            )
            result = service.ingest_folder(directory)
        self.assertEqual((result.total_received, result.persisted), (1, 1))
        profile = self.repository.list_all()[0]
        self.assertEqual(profile.source, "uploaded_file")
        self.assertEqual(profile.source_reference, profile.resume_sha256)
        self.assertEqual(profile.raw_data["raw_marker"], "evidence")

    def test_repeated_resume_digest_does_not_create_duplicate(self):
        record = [(digest("same"), parsed())]
        self.assertEqual(self.service.ingest_parsed_records(record).persisted, 1)
        result = self.service.ingest_parsed_records(record)
        self.assertEqual((result.duplicates, result.persisted, len(self.repository.list_all())), (1, 0, 1))

    def test_only_resume_hash_deduplicates_without_verified_source_applicant_id(self):
        same_email = [(digest("one"), parsed("First Name")), (digest("two"), parsed("Second Name"))]
        result = self.service.ingest_parsed_records(same_email)
        self.assertEqual((result.persisted, result.duplicates), (2, 0))
        self.assertEqual(len(self.repository.list_all()), 2)

        no_email = [
            (digest("three"), parsed("Same Name", email=None)),
            (digest("four"), parsed("Same Name", email=None)),
        ]
        self.assertEqual(self.service.ingest_parsed_records(no_email).persisted, 2)
        self.assertEqual(len(self.repository.list_all()), 4)

        same_hash = self.service.ingest_parsed_records([
            (digest("one"), parsed("Different Email", email="other@example.test")),
        ])
        self.assertEqual((same_hash.persisted, same_hash.duplicates), (0, 1))
        self.assertEqual(len(self.repository.list_all()), 4)

    def test_missing_optional_fields_remain_missing(self):
        result = self.service.ingest_parsed_records([(digest("minimal"), parsed(
            email=None, phone=None, skills=None, education=None, projects=None, experience=None, cgpa="unknown",
        ))])
        self.assertEqual(result.persisted, 1)
        profile = self.repository.list_all()[0]
        self.assertIsNone(profile.email)
        self.assertEqual((profile.skills, profile.education, profile.projects, profile.experience), ([], [], [], []))
        self.assertIsNone(profile.cgpa)
        self.assertIsNone(profile.location)

    def test_source_applicant_id_is_a_verified_identity_key(self):
        first = CandidateProfile(
            source="partner_import", source_reference="untrusted-ref",
            applicant_id="partner-123", resume_sha256=digest("partner-resume-1"),
            name="First Name", email="first@example.test",
        )
        second = CandidateProfile(
            source="partner_import", source_reference="untrusted-ref",
            applicant_id="partner-123", resume_sha256=digest("partner-resume-2"),
            name="Updated Name", email="updated@example.test",
        )
        different_source = CandidateProfile(
            source="other_import", source_reference="untrusted-ref",
            applicant_id="partner-123", resume_sha256=digest("partner-resume-3"),
            name="Different Source",
        )

        persisted_first = self.repository.upsert(first)
        persisted_duplicate = self.repository.upsert(second)
        persisted_other_source = self.repository.upsert(different_source)

        self.assertEqual(persisted_first.profile_id, persisted_duplicate.profile_id)
        self.assertNotEqual(persisted_first.profile_id, persisted_other_source.profile_id)
        self.assertEqual(len(self.repository.list_all()), 2)

    def test_search_ready_retrieval_excludes_failed_or_inactive_profiles(self):
        self.service.ingest_parsed_records([(digest("ready"), parsed())])
        self.repository.upsert(CandidateProfile(
            source="uploaded_file", source_reference=digest("inactive"), resume_sha256=digest("inactive"),
            extraction_status="parsed", profile_status="inactive",
        ))
        self.repository.upsert(CandidateProfile(
            source="uploaded_file", source_reference=digest("failed"), resume_sha256=digest("failed"),
            extraction_status="failed", profile_status="active",
        ))
        self.assertEqual(len(self.repository.list_search_ready()), 1)

    def test_malformed_resume_does_not_corrupt_valid_record(self):
        result = self.service.ingest_parsed_records([
            (digest("valid"), parsed()),
            (digest("invalid"), parsed(name=None, resume_extraction_status="failed")),
        ])
        self.assertEqual((result.persisted, len(result.failed_records), len(self.repository.list_all())), (1, 1, 1))

    def test_repository_batch_rolls_back(self):
        valid = CandidateProfile(source="uploaded_file", source_reference=digest("valid"), resume_sha256=digest("valid"))
        invalid = CandidateProfile(source=None, source_reference=digest("invalid"), resume_sha256=digest("invalid"))
        with self.assertRaises(Exception):
            self.repository.upsert_many([valid, invalid])
        self.assertEqual(self.repository.list_all(), [])

    def test_ingestion_logs_no_profile_pii_on_persistence_failure(self):
        logger = logging.getLogger("candidate-profile-test")
        captured = []
        handler = logging.Handler()
        handler.emit = lambda record: captured.append(record.getMessage())
        logger.addHandler(handler)
        logger.setLevel(logging.ERROR)
        try:
            service = CandidateProfileIngestionService(FailingRepository(self.repository.session_factory), logger=logger)
            result = service.ingest_parsed_records([(digest("failure"), parsed("Private Name", email="private@example.test"))])
        finally:
            logger.removeHandler(handler)
        self.assertEqual(result.errors, [{"code": "persistence_error"}])
        output = " ".join(captured)
        self.assertNotIn("Private Name", output)
        self.assertNotIn("private@example.test", output)

    def test_profile_code_has_no_external_or_browser_integration(self):
        content = (BACKEND_DIR / "services" / "candidate_profile_ingestion_service.py").read_text(encoding="utf-8").lower()
        for forbidden in ("selenium", "playwright", "webdriver", "requests", "httpx", "browser"):
            self.assertNotIn(forbidden, content)
