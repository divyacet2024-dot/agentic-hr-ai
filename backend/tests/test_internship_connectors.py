"""Focused tests for Phase 3.1A internship connector foundation."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from connectors.config import ConnectorsConfig
from connectors.connector_registry import ConnectorRegistry
from connectors.connectors.internshala_connector import InternshalaConnector
from connectors.credential_vault import EnvCredentialVault
from connectors.models import InternshipApplicant
from connectors.normalization import normalize_aicte, normalize_generic, normalize_internshala


class TestInternshipApplicantNormalization(unittest.TestCase):
    def test_applicant_creation(self):
        applicant = InternshipApplicant(applicant_id="app-1", source="manual", candidate_name="Candidate")
        self.assertEqual(applicant.applicant_id, "app-1")
        self.assertEqual(applicant.skills, [])
        self.assertIsNone(applicant.email)

    def test_normalize_internshala(self):
        applicant = normalize_internshala({
            "id": "intern-1", "student_name": "Applicant", "student_email": "a@example.test",
            "student_phone": "123", "college_name": "College", "course_name": "BTech",
            "internship_duration": "3 months", "stipend": "12000", "skill_tags": ["Python", "SQL"],
            "status_value": "reviewing",
        })
        self.assertEqual(applicant.source, "internshala")
        self.assertEqual(applicant.stipend, 12000.0)
        self.assertEqual(applicant.skills, ["python", "sql"])
        self.assertEqual(applicant.phone, "123")

    def test_normalize_aicte(self):
        applicant = normalize_aicte({
            "applicant_id": "aicte-1", "name": "Applicant", "programme": "MCA",
            "allowance": 8000, "technical_skills": ["Java"],
        })
        self.assertEqual(applicant.source, "aicte")
        self.assertEqual(applicant.course, "MCA")
        self.assertEqual(applicant.stipend, 8000.0)
        self.assertEqual(applicant.skills, ["java"])

    def test_normalize_generic_and_missing_optional_fields(self):
        applicant = normalize_generic({"id": "generic-1", "name": "Applicant"}, "partner")
        self.assertEqual(applicant.source, "partner")
        self.assertIsNone(applicant.email)
        self.assertIsNone(applicant.phone)
        self.assertIsNone(applicant.stipend)
        self.assertEqual(applicant.skills, [])


class TestInternshalaConnector(unittest.TestCase):
    def test_can_be_instantiated_and_is_safe_when_unconfigured(self):
        config = ConnectorsConfig()
        config.connectors["internshala"] = ""
        connector = InternshalaConnector(credential_vault=EnvCredentialVault(), config=config)
        self.assertEqual(connector.name, "internshala")
        self.assertEqual(connector.execute("list_applicants"), {
            "status": "error", "message": "Official integration not configured."
        })

    def test_registry_discovers_internshala(self):
        config = ConnectorsConfig()
        registry = ConnectorRegistry(config=config)
        registry.register_builtin()
        descriptor = registry.get_descriptor("internshala")
        self.assertIsNotNone(descriptor)
        self.assertIn("internship.applicants", descriptor["capabilities"])

    def test_connector_source_contains_no_browser_automation(self):
        import inspect

        implementation = inspect.getsource(InternshalaConnector).lower()
        for prohibited in ("selenium", "playwright", "webdriver", "scrape"):
            self.assertNotIn(prohibited, implementation)


if __name__ == "__main__":
    unittest.main()
