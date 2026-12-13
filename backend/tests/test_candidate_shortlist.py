"""Focused Phase 4.3 tests for persistent requirement-specific shortlists."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.middleware import get_current_user, require_permissions
from auth.models import User
from auth.role_manager import RoleManager
from connectors.audit_logger import ConnectorAuditLogger
from database import Base
from models.candidate_profile import CandidateProfile
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository, ShortlistEntryInput
from services.candidate_shortlist_service import CandidateShortlistService


class TestCandidateShortlist(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.profiles = CandidateProfileRepository(self.factory)
        self.requirements = CandidateRequirementService(self.factory)
        self.repository = CandidateShortlistRepository(self.factory)
        self.audit = ConnectorAuditLogger(enabled=True)
        self.service = CandidateShortlistService(self.requirements, self.profiles, self.repository, self.audit)
        self.requirement = self.requirements.create({"job_role": "Developer", "required_skills": ["python"]}, created_by="hr-1")
        self.profile = self.profiles.upsert(CandidateProfile(
            source="uploaded_file", source_reference="resume-one", resume_sha256="a" * 64,
            name="Private Candidate", email="private@example.test", phone="12345", skills=["python"],
            extraction_status="parsed", profile_status="active", raw_data={"private": "data"},
        ))

    def tearDown(self):
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_create_duplicate_retrieve_and_remove_shortlist(self):
        first = self.service.add(self.requirement.requirement_id, self.profile.profile_id, created_by="hr-1", decision_note="Strong fit")
        second = self.service.add(self.requirement.requirement_id, self.profile.profile_id, created_by="hr-1")
        self.assertEqual(first["shortlist_id"], second["shortlist_id"])
        self.assertEqual(len(self.service.get_by_requirement(self.requirement.requirement_id)), 1)
        removed = self.service.remove(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        self.assertEqual(removed["status"], "removed")
        self.assertEqual(self.service.get_by_requirement(self.requirement.requirement_id), [])
        self.assertIsNotNone(self.profiles.get(self.profile.profile_id))

    def test_invalid_requirement_and_candidate_are_rejected(self):
        with self.assertRaises(ValueError):
            self.service.add("missing", self.profile.profile_id, created_by="hr-1")
        with self.assertRaises(ValueError):
            self.service.add(self.requirement.requirement_id, "missing", created_by="hr-1")

    def test_relationships_and_same_name_candidates_remain_separate(self):
        other_requirement = self.requirements.create({"job_role": "Analyst", "required_skills": ["python"]}, created_by="hr-1")
        same_name = self.profiles.upsert(CandidateProfile(
            source="uploaded_file", source_reference="resume-two", resume_sha256="b" * 64,
            name="Private Candidate", email="private@example.test", skills=["python"], raw_data={},
        ))
        self.service.add(self.requirement.requirement_id, self.profile.profile_id, created_by="hr-1")
        self.service.add(self.requirement.requirement_id, same_name.profile_id, created_by="hr-1")
        self.service.add(other_requirement.requirement_id, self.profile.profile_id, created_by="hr-1")
        self.assertEqual(len(self.service.get_by_requirement(self.requirement.requirement_id)), 2)
        self.assertEqual(len(self.service.get_by_requirement(other_requirement.requirement_id)), 1)

    def test_atomic_batch_and_rollback_on_database_failure(self):
        second = self.profiles.upsert(CandidateProfile(
            source="uploaded_file", source_reference="resume-two", resume_sha256="b" * 64, name="Second", raw_data={},
        ))
        entries = [
            ShortlistEntryInput(self.requirement.requirement_id, self.profile.profile_id, "hr-1"),
            ShortlistEntryInput(self.requirement.requirement_id, second.profile_id, "hr-1"),
        ]
        self.assertEqual(len(self.repository.add_many(entries)), 2)
        bad = ShortlistEntryInput(self.requirement.requirement_id, "invalid-profile", None)
        third = self.profiles.upsert(CandidateProfile(
            source="uploaded_file", source_reference="resume-three", resume_sha256="c" * 64, name="Third", raw_data={},
        ))
        with self.assertRaises(Exception):
            self.repository.add_many([
                ShortlistEntryInput(self.requirement.requirement_id, third.profile_id, "hr-1"), bad,
            ])
        self.assertIsNone(self.repository.get_status(self.requirement.requirement_id, third.profile_id))

    def test_audit_is_metadata_only(self):
        self.service.add(self.requirement.requirement_id, self.profile.profile_id, created_by="hr-1", decision_note="Private note")
        self.service.remove(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        records = self.audit.get_records()
        self.assertEqual([record["action"] for record in records], ["shortlisted", "removed"])
        serialized = str(records)
        for forbidden in ("Private Candidate", "private@example.test", "12345", "Private note", "private"):
            self.assertNotIn(forbidden, serialized)

    def test_rbac_admin_hr_manager_allowed_recruiter_and_unauthenticated_denied(self):
        roles = RoleManager()
        self.assertTrue(roles.has_permission("admin", "candidate_profiles.shortlist"))
        self.assertTrue(roles.has_permission("hr_manager", "candidate_profiles.shortlist"))
        self.assertFalse(roles.has_permission("recruiter", "candidate_profiles.shortlist"))
        auth = SimpleNamespace(config=SimpleNamespace(auth_enabled=True), has_permission=lambda user, permission: False)
        user = User(user_id="recruiter", email="r@example.test", password_hash="", name="Recruiter", role="recruiter")
        with self.assertRaises(HTTPException) as denied:
            require_permissions(["candidate_profiles.shortlist"])(user=user, service=auth)
        self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(HTTPException) as unauthenticated:
            get_current_user(credentials=None, service=auth)
        self.assertEqual(unauthenticated.exception.status_code, 401)

    def test_shortlist_code_has_no_external_or_browser_dependencies(self):
        for name in ("candidate_shortlist_repository.py", "candidate_shortlist_service.py"):
            content = (BACKEND_DIR / "services" / name).read_text(encoding="utf-8").lower()
            for forbidden in ("httpx", "requests", "selenium", "playwright", "webdriver", "browser"):
                self.assertNotIn(forbidden, content)

