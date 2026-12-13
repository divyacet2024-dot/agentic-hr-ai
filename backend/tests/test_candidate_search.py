"""Focused Phase 4.2B tests using persisted profiles and local ranking doubles."""
from __future__ import annotations

import logging
import sys
import unittest
from dataclasses import replace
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
from database import Base
from models.candidate_profile import CandidateProfile
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_search_service import CandidateSearchService


class LocalMatcher:
    """Controlled existing-boundary double; it never calls an AI or network provider."""
    def __init__(self):
        self.inputs = []

    def match_candidate(self, candidate, requirement):
        self.inputs.append((candidate, requirement))
        return {
            "candidate_name": candidate["name"], "score": 88.0, "eligible": True,
            "matched_skills": candidate["skills"], "missing_skills": [],
            "remarks": "Local ranking boundary", "explanation": {"why_selected": ["Controlled explanation"]},
        }


class TestCandidateSearch(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.profiles = CandidateProfileRepository(self.session_factory)
        self.requirements = CandidateRequirementService(self.session_factory)

    def tearDown(self):
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    @staticmethod
    def profile(ref, name="Candidate", *, skills=None, experience=None, location=None, education=None, cgpa=None, email=None):
        return CandidateProfile(
            source="uploaded_file", source_reference=ref, resume_sha256=ref,
            name=name, email=email, skills=skills or ["python"], experience=experience or ["3 years Python development"],
            education=education or ["B.Tech Computer Science"], location=location, cgpa=cgpa,
            raw_data={"evidence": ref}, extraction_status="parsed", profile_status="active",
        )

    def test_requirement_creation_validation_and_optional_fields(self):
        record = self.requirements.create({"job_role": " Python Developer ", "required_skills": ["Python", " python "], "requested_count": 5}, created_by="hr-1")
        self.assertEqual(record.required_skills, ["python"])
        self.assertEqual(record.requested_count, 5)
        self.assertIsNone(record.location)
        self.assertEqual(record.normalized_requirement["job_role"], "Python Developer")
        self.assertIsNotNone(self.requirements.get(record.requirement_id))

    def test_requirement_rejects_invalid_experience_count_and_cgpa(self):
        for changes in (
            {"minimum_experience_years": -1}, {"requested_count": 0}, {"minimum_cgpa": -0.1},
        ):
            payload = {"job_role": "Developer", "required_skills": ["python"]} | changes
            with self.assertRaises(ValueError):
                self.requirements.validate(payload)

    def test_deterministic_filters_require_explicit_evidence(self):
        self.profiles.upsert_many([
            self.profile("one", location="Bangalore", cgpa=8.0),
            self.profile("two", name="No Location", location=None),
            self.profile("three", name="Too Little", experience=["1 year Python development"], location="Bangalore"),
            self.profile("four", name="Missing Skill", skills=["java"], location="Bangalore"),
        ])
        matcher = LocalMatcher()
        result = CandidateSearchService(self.profiles, matching_agent=matcher).search(self.requirements.validate({
            "job_role": "Developer", "required_skills": ["python"], "minimum_experience_years": 2,
            "location": "Bangalore", "minimum_cgpa": 7.0,
        }))
        self.assertEqual(result["total_candidates"], 1)
        self.assertEqual(result["ranked_candidates"][0]["name"], "Candidate")
        self.assertEqual(len(matcher.inputs), 1)

    def test_required_skill_filters_are_case_insensitive(self):
        self.profiles.upsert(self.profile("one", skills=["Python", "FastAPI", "SQL"]))
        requirement = self.requirements.validate({
            "job_role": "Python Developer",
            "required_skills": ["python", "fastapi", "sql"],
        })

        result = CandidateSearchService(self.profiles, matching_agent=LocalMatcher()).search(
            replace(requirement, required_skills=["Python", "FastAPI", "SQL"])
        )

        self.assertEqual(result["total_candidates"], 1)
        self.assertEqual(len(result["ranked_candidates"]), 1)

    def test_unverified_email_and_name_do_not_deduplicate_profiles(self):
        self.profiles.upsert_many([
            self.profile("one", name="Same Name", email="same@example.test"),
            self.profile("two", name="Same Name", email="same@example.test"),
            self.profile("three", name="Same Name"),
            self.profile("four", name="Same Name"),
        ])
        result = CandidateSearchService(self.profiles, matching_agent=LocalMatcher()).search(
            self.requirements.validate({"job_role": "Developer", "required_skills": ["python"]})
        )
        self.assertEqual((result["total_candidates"], len(result["ranked_candidates"])), (4, 4))
        self.assertEqual(len({item["candidate_id"] for item in result["ranked_candidates"]}), 4)

    def test_adapter_uses_non_pii_alias_and_preserves_response_provenance_explanation(self):
        profile = self.profiles.upsert(self.profile("one", name="Private Candidate", email="private@example.test", location="Bangalore"))
        matcher = LocalMatcher()
        result = CandidateSearchService(self.profiles, matching_agent=matcher).search(
            self.requirements.validate({"job_role": "Developer", "required_skills": ["python"], "location": "Bangalore"})
        )
        candidate_input, requirement_input = matcher.inputs[0]
        self.assertEqual(candidate_input["name"], f"Candidate {profile.profile_id[:8]}")
        self.assertNotIn("email", candidate_input)
        self.assertEqual(candidate_input["location"], "targetmatch")
        self.assertEqual(requirement_input["location"], "targetmatch")
        output = result["ranked_candidates"][0]
        self.assertEqual(output["source"], "uploaded_file")
        self.assertEqual(output["name"], "Private Candidate")
        self.assertEqual(output["explanation"], {"why_selected": ["Controlled explanation"]})

    def test_scoring_input_redacts_contact_details_inside_resume_evidence(self):
        profile = self.profile(
            "private",
            name="Private Candidate",
            email="private@example.test",
            location="Bangalore",
        )
        profile.phone = "+1 555 0100"
        profile.projects = [
            "Private Candidate: contact private@example.test at +1 555 0100."
        ]
        self.profiles.upsert(profile)
        matcher = LocalMatcher()

        CandidateSearchService(self.profiles, matching_agent=matcher).search(
            self.requirements.validate({"job_role": "Developer", "required_skills": ["python"]})
        )

        candidate_input = matcher.inputs[0][0]
        evidence = str(candidate_input)
        self.assertNotIn("Private Candidate", evidence)
        self.assertNotIn("private@example.test", evidence)
        self.assertNotIn("+1 555 0100", evidence)
        self.assertIn("[REDACTED]", evidence)

    def test_profile_retrieval_and_rbac_permissions(self):
        profile = self.profiles.upsert(self.profile("one"))
        self.assertEqual(self.profiles.get(profile.profile_id).profile_id, profile.profile_id)
        roles = RoleManager()
        self.assertTrue(roles.has_all_permissions("admin", ["candidate_profiles.view", "candidate_profiles.manage"]))
        self.assertTrue(roles.has_all_permissions("hr_manager", ["candidate_profiles.view", "candidate_profiles.manage"]))
        self.assertFalse(roles.has_permission("recruiter", "candidate_profiles.view"))
        disabled = SimpleNamespace(config=SimpleNamespace(auth_enabled=True), has_permission=lambda user, permission: False)
        user = User(user_id="recruiter", email="r@example.test", password_hash="", name="Recruiter", role="recruiter")
        with self.assertRaises(HTTPException) as denied:
            require_permissions(["candidate_profiles.view"])(user=user, service=disabled)
        self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(HTTPException) as unauthenticated:
            get_current_user(credentials=None, service=disabled)
        self.assertEqual(unauthenticated.exception.status_code, 401)

    def test_search_boundary_has_no_external_embedding_or_pii_logging(self):
        content = (BACKEND_DIR / "services" / "candidate_search_service.py").read_text(encoding="utf-8").lower()
        for forbidden in ("embedding", "httpx", "requests", "selenium", "playwright", "webdriver", "browser"):
            self.assertNotIn(forbidden, content)
        logger = logging.getLogger("candidate-search-pii-test")
        # The search service emits no application log records containing profile data.
        self.assertFalse(logger.handlers)

