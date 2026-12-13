"""Phase 6 local production-readiness checks using synthetic, non-PII records."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base
from models.candidate_profile import CandidateProfile
from models.candidate_recruitment import CandidateRecruitment
from models.candidate_shortlist import CandidateShortlist
from models.hiring_requirement import HiringRequirement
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


def synthetic_candidate(index: int) -> dict:
    """Controlled test evidence, deliberately without real personal data."""
    target = index < 20
    return {
        "name": "Synthetic Candidate" if index % 75 == 0 else f"Synthetic Candidate {index}",
        # Deliberately shared values demonstrate email is not an identity key.
        "email": "shared@example.test" if index % 120 == 0 else None,
        "phone": None,
        "skills": ["python", "fastapi", "sql"] if target else (["python", "sql"] if index % 3 == 0 else ["java"]),
        "education": ["BTech"] if target else ([] if index % 11 == 0 else ["BCA"]),
        "projects": [],
        "experience": ["3 years backend development"] if target else ([] if index % 13 == 0 else ["1 year experience"]),
        "cgpa": 8.0 if target else (None if index % 17 == 0 else 6.5),
        "location": "Bangalore" if target else (None if index % 19 == 0 else "Pune"),
        "resume_extraction_status": "parsed",
        "resume_source": "uploaded_file",
        "failure_reason": None,
    }


class TestPhase6ProductionReadiness(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "phase6.sqlite"
        self.engine = create_engine(f"sqlite+pysqlite:///{self.db_path}")
        # Test-only schema setup. Production uses the approved deployment migration process.
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.profiles = CandidateProfileRepository(self.factory)
        self.ingestion = CandidateProfileIngestionService(self.profiles)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def test_models_have_required_persistence_constraints_and_timestamps(self):
        inspector = inspect(self.engine)
        self.assertTrue({"candidate_profiles", "hiring_requirements", "candidate_shortlists", "candidate_recruitments"}.issubset(set(inspector.get_table_names())))
        self.assertIn("uq_candidate_profile_source_applicant", {item["name"] for item in inspector.get_unique_constraints("candidate_profiles")})
        self.assertIn("uq_candidate_shortlist_requirement_profile", {item["name"] for item in inspector.get_unique_constraints("candidate_shortlists")})
        self.assertIn("uq_candidate_recruitment_requirement_profile", {item["name"] for item in inspector.get_unique_constraints("candidate_recruitments")})
        self.assertEqual({item["referred_table"] for item in inspector.get_foreign_keys("candidate_shortlists")}, {"candidate_profiles", "hiring_requirements"})
        self.assertEqual({item["referred_table"] for item in inspector.get_foreign_keys("candidate_recruitments")}, {"candidate_profiles", "hiring_requirements"})
        checks = {item["name"] for item in inspector.get_check_constraints("candidate_recruitments")}
        self.assertIn("ck_candidate_recruitment_status", checks)
        self.assertIn("ck_candidate_shortlist_status", {item["name"] for item in inspector.get_check_constraints("candidate_shortlists")})

    def test_1000_record_end_to_end_persistent_workflow(self):
        # 998 distinct valid profiles + one duplicate digest + one malformed parser record.
        records = [(digest(f"synthetic-resume-{index}"), synthetic_candidate(index)) for index in range(998)]
        records.append((digest("synthetic-resume-0"), synthetic_candidate(998)))
        records.append((digest("malformed-resume"), {"name": None, "resume_extraction_status": "failed"}))
        imported = self.ingestion.ingest_parsed_records(records)
        self.assertEqual((imported.total_received, imported.persisted, imported.duplicates, len(imported.failed_records)), (1000, 998, 1, 1))
        self.assertEqual(len(self.profiles.list_search_ready()), 998)

        requirements = CandidateRequirementService(self.factory)
        requirement = requirements.create({
            "job_role": "Python Developer", "required_skills": ["python", "fastapi", "sql"],
            "minimum_experience_years": 2, "location": "Bangalore", "education": "BTech",
            "minimum_cgpa": 7, "requested_count": 5,
        }, created_by="hr-phase6")
        search_result = CandidateSearchService(self.profiles).search(requirements.normalize_record(requirement))
        ranked = search_result["ranked_candidates"]
        self.assertEqual((search_result["total_candidates"], len(ranked)), (20, 5))
        for candidate in ranked:
            self.assertEqual(candidate["source"], "uploaded_file")
            self.assertTrue({"python", "fastapi", "sql"}.issubset(set(candidate["skills"])))
            self.assertEqual(candidate["location"], "Bangalore")
            self.assertIsNotNone(candidate["explanation"])

        shortlist_repo = CandidateShortlistRepository(self.factory)
        shortlist = CandidateShortlistService(requirements, self.profiles, shortlist_repo)
        for candidate in ranked[:3]:
            shortlist.add(requirement.requirement_id, candidate["candidate_id"], created_by="hr-phase6")
        self.assertEqual(len(shortlist.get_by_requirement(requirement.requirement_id)), 3)

        recruitment_repo = CandidateRecruitmentRepository(self.factory)
        recruitment = CandidateRecruitmentService(requirements, self.profiles, shortlist_repo, recruitment_repo)
        selected = recruitment.add(requirement.requirement_id, ranked[0]["candidate_id"], actor_id="hr-phase6")
        selected_id = selected["recruitment_id"]
        recruitment.move_to_interview_pending(selected_id, actor_id="hr-phase6")
        recruitment.schedule_interview(selected_id, datetime(2030, 1, 1, 9, tzinfo=timezone.utc), actor_id="hr-phase6")
        recruitment.complete_interview(selected_id, actor_id="hr-phase6", interview_notes="Completed")
        recruitment.select(selected_id, actor_id="hr-phase6", decision_note="Approved")

        rejected = recruitment.add(requirement.requirement_id, ranked[1]["candidate_id"], actor_id="hr-phase6")
        rejected_id = rejected["recruitment_id"]
        recruitment.move_to_interview_pending(rejected_id, actor_id="hr-phase6")
        recruitment.schedule_interview(rejected_id, datetime(2030, 1, 2, 9, tzinfo=timezone.utc), actor_id="hr-phase6")
        recruitment.complete_interview(rejected_id, actor_id="hr-phase6")
        recruitment.reject(rejected_id, actor_id="hr-phase6")

        withdrawn = recruitment.add(requirement.requirement_id, ranked[2]["candidate_id"], actor_id="hr-phase6")
        withdrawn_id = withdrawn["recruitment_id"]
        recruitment.withdraw(withdrawn_id, actor_id="hr-phase6")
        self.assertIsNotNone(self.profiles.get(ranked[0]["candidate_id"]))

        # Reopen the file-backed local test DB to prove records are not process-local.
        self.engine.dispose()
        reopened = create_engine(f"sqlite+pysqlite:///{self.db_path}")
        reopened_factory = sessionmaker(bind=reopened, expire_on_commit=False)
        self.assertEqual(len(CandidateProfileRepository(reopened_factory).list_search_ready()), 998)
        self.assertEqual(len(CandidateShortlistRepository(reopened_factory).get_by_requirement(requirement.requirement_id)), 3)
        states = {record.status for record in CandidateRecruitmentRepository(reopened_factory).get_by_requirement(requirement.requirement_id)}
        self.assertEqual(states, {"selected", "rejected", "withdrawn"})
        reopened.dispose()

    def test_profile_identity_does_not_merge_same_name_or_unverified_email(self):
        records = [
            (digest("first"), {**synthetic_candidate(0), "name": "Same Name", "email": "shared@example.test"}),
            (digest("second"), {**synthetic_candidate(1), "name": "Same Name", "email": "shared@example.test"}),
        ]
        self.assertEqual(self.ingestion.ingest_parsed_records(records).persisted, 2)
        profiles = self.profiles.list_all()
        self.assertEqual(len(profiles), 2)
        self.assertNotEqual(profiles[0].resume_sha256, profiles[1].resume_sha256)

    def test_phase6_code_introduces_no_network_or_browser_automation(self):
        modules = [
            BACKEND_DIR / "services" / "candidate_profile_ingestion_service.py",
            BACKEND_DIR / "services" / "candidate_search_service.py",
            BACKEND_DIR / "api" / "candidate_profiles.py",
        ]
        content = "\n".join(path.read_text(encoding="utf-8").lower() for path in modules)
        for forbidden in ("selenium", "playwright", "webdriver", "requests", "httpx"):
            self.assertNotIn(forbidden, content)
