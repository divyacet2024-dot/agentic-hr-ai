"""Focused Phase 4.4 lifecycle tests using local in-memory persistence only."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path: sys.path.insert(0, str(BACKEND_DIR))

from auth.middleware import get_current_user, require_permissions
from auth.models import User
from auth.role_manager import RoleManager
from connectors.audit_logger import ConnectorAuditLogger
from database import Base
from models.candidate_profile import CandidateProfile
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_recruitment_repository import CandidateRecruitmentRepository, RecruitmentEntryInput
from services.candidate_recruitment_service import CandidateRecruitmentService
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository, ShortlistEntryInput


class TestCandidateRecruitment(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.profiles = CandidateProfileRepository(self.factory)
        self.requirements = CandidateRequirementService(self.factory)
        self.shortlists = CandidateShortlistRepository(self.factory)
        self.repository = CandidateRecruitmentRepository(self.factory)
        self.audit = ConnectorAuditLogger(enabled=True)
        self.service = CandidateRecruitmentService(self.requirements, self.profiles, self.shortlists, self.repository, self.audit)
        self.requirement = self.requirements.create({"job_role": "Developer", "required_skills": ["python"]}, created_by="hr-1")
        self.profile = self.profiles.upsert(CandidateProfile(source="uploaded_file", source_reference="one", resume_sha256="a" * 64,
            name="Private Candidate", email="private@example.test", phone="12345", skills=["python"], raw_data={}))
        self.shortlists.add(ShortlistEntryInput(self.requirement.requirement_id, self.profile.profile_id, "hr-1"))

    def tearDown(self):
        Base.metadata.drop_all(self.engine); self.engine.dispose()

    def test_create_idempotent_retrieve_pipeline_and_profile_survives(self):
        first = self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        second = self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        self.assertEqual(first["recruitment_id"], second["recruitment_id"])
        self.assertEqual(len(self.service.get_by_requirement(self.requirement.requirement_id)), 1)
        self.assertEqual(self.service.get(first["recruitment_id"])["status"], "shortlisted")
        self.service.transition(first["recruitment_id"], "rejected", actor_id="hr-1")
        self.assertIsNotNone(self.profiles.get(self.profile.profile_id))

    def test_requires_active_shortlist_and_valid_entities(self):
        unshortlisted = self.profiles.upsert(CandidateProfile(source="uploaded_file", source_reference="two", resume_sha256="b" * 64, name="Other", raw_data={}))
        with self.assertRaisesRegex(ValueError, "active_shortlist_required"):
            self.service.add(self.requirement.requirement_id, unshortlisted.profile_id, actor_id="hr-1")
        with self.assertRaisesRegex(ValueError, "requirement_not_found"):
            self.service.add("missing", self.profile.profile_id, actor_id="hr-1")
        with self.assertRaisesRegex(ValueError, "candidate_profile_not_found"):
            self.service.add(self.requirement.requirement_id, "missing", actor_id="hr-1")
        self.shortlists.remove(self.requirement.requirement_id, self.profile.profile_id)
        with self.assertRaisesRegex(ValueError, "active_shortlist_required"):
            self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")

    def test_valid_transitions_interview_and_final_decision(self):
        entry = self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        rid = entry["recruitment_id"]
        self.assertEqual(self.service.transition(rid, "interview_pending", actor_id="hr-1")["status"], "interview_pending")
        scheduled = datetime(2027, 1, 2, 9, 0, tzinfo=timezone.utc)
        self.assertEqual(self.service.transition(rid, "interview_scheduled", actor_id="hr-1", scheduled_at=scheduled)["status"], "interview_scheduled")
        self.assertEqual(self.service.transition(rid, "interviewed", actor_id="hr-1", interview_notes="Private interview note")["status"], "interviewed")
        self.assertEqual(self.service.transition(rid, "selected", actor_id="hr-1", decision_note="Private decision")["status"], "selected")

    def test_invalid_transitions_and_withdrawal_are_enforced(self):
        entry = self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        rid = entry["recruitment_id"]
        with self.assertRaisesRegex(ValueError, "invalid_transition"):
            self.service.transition(rid, "interview_scheduled", actor_id="hr-1", scheduled_at=datetime.now(timezone.utc))
        self.service.transition(rid, "withdrawn", actor_id="hr-1")
        for target in ("selected", "interview_pending", "rejected"):
            with self.assertRaisesRegex(ValueError, "invalid_transition"):
                self.service.transition(rid, target, actor_id="hr-1")

    def test_candidate_can_participate_in_multiple_requirements_and_same_names_do_not_collide(self):
        other_requirement = self.requirements.create({"job_role": "Analyst", "required_skills": ["python"]}, created_by="hr-1")
        self.shortlists.add(ShortlistEntryInput(other_requirement.requirement_id, self.profile.profile_id, "hr-1"))
        first = self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        second = self.service.add(other_requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        self.assertNotEqual(first["recruitment_id"], second["recruitment_id"])
        same_name = self.profiles.upsert(CandidateProfile(source="uploaded_file", source_reference="two", resume_sha256="b" * 64, name="Private Candidate", raw_data={}))
        self.shortlists.add(ShortlistEntryInput(self.requirement.requirement_id, same_name.profile_id, "hr-1"))
        self.service.add(self.requirement.requirement_id, same_name.profile_id, actor_id="hr-1")
        self.assertEqual(len(self.service.get_by_requirement(self.requirement.requirement_id)), 2)

    def test_atomic_batch_and_rollback(self):
        second = self.profiles.upsert(CandidateProfile(source="uploaded_file", source_reference="two", resume_sha256="b" * 64, name="Second", raw_data={}))
        self.shortlists.add(ShortlistEntryInput(self.requirement.requirement_id, second.profile_id, "hr-1"))
        self.assertEqual(len(self.repository.create_many([
            RecruitmentEntryInput(self.requirement.requirement_id, self.profile.profile_id, "hr-1"),
            RecruitmentEntryInput(self.requirement.requirement_id, second.profile_id, "hr-1"),
        ])), 2)
        third = self.profiles.upsert(CandidateProfile(source="uploaded_file", source_reference="three", resume_sha256="c" * 64, name="Third", raw_data={}))
        with self.assertRaises(Exception):
            self.repository.create_many([
                RecruitmentEntryInput(self.requirement.requirement_id, third.profile_id, "hr-1"),
                RecruitmentEntryInput(self.requirement.requirement_id, "bad", None),
            ])
        self.assertIsNone(self.repository.get_for_candidate(self.requirement.requirement_id, third.profile_id))

    def test_audit_is_metadata_only_and_rbac_is_narrow(self):
        entry = self.service.add(self.requirement.requirement_id, self.profile.profile_id, actor_id="hr-1")
        self.service.transition(entry["recruitment_id"], "interview_pending", actor_id="hr-1")
        records = self.audit.get_records()
        self.assertEqual(records[0]["action"], "candidate_added")
        self.assertEqual(records[1]["previous_status"], "shortlisted")
        serialized = str(records)
        for forbidden in ("Private Candidate", "private@example.test", "12345", "raw_data", "token", "Private interview"):
            self.assertNotIn(forbidden, serialized)
        roles = RoleManager()
        self.assertTrue(roles.has_permission("admin", "candidate_profiles.recruitment"))
        self.assertTrue(roles.has_permission("hr_manager", "candidate_profiles.recruitment"))
        self.assertFalse(roles.has_permission("recruiter", "candidate_profiles.recruitment"))
        auth = SimpleNamespace(config=SimpleNamespace(auth_enabled=True), has_permission=lambda user, permission: False)
        user = User(user_id="r", email="r@example.test", password_hash="", name="R", role="recruiter")
        with self.assertRaises(HTTPException): require_permissions(["candidate_profiles.recruitment"])(user=user, service=auth)
        with self.assertRaises(HTTPException): get_current_user(credentials=None, service=auth)

    def test_no_external_or_browser_dependencies(self):
        for name in ("candidate_recruitment_repository.py", "candidate_recruitment_service.py"):
            content = (BACKEND_DIR / "services" / name).read_text(encoding="utf-8").lower()
            for term in ("httpx", "requests", "selenium", "playwright", "webdriver", "browser"):
                self.assertNotIn(term, content)
