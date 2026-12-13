"""Focused SQLAlchemy tests for Phase 3.2 internship applicant persistence."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any, Dict

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from connectors.models import ConnectorResponse, InternshipApplicant
from database import Base
from services.internship_applicant_repository import InternshipApplicantRepository
from services.internship_ingestion_service import InternshipIngestionService


class StubConnectorManager:
    """Controlled unit-test connector boundary, not a production source."""

    def __init__(self, connector_response: ConnectorResponse) -> None:
        self.connector_response = connector_response

    def execute(self, source: str, operation: str, params: Dict[str, Any]) -> ConnectorResponse:
        return self.connector_response


class TestInternshipApplicantPersistence(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.repository = InternshipApplicantRepository(sessionmaker(bind=self.engine, expire_on_commit=False))

    def tearDown(self):
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    @staticmethod
    def applicant(source: str = "internshala", applicant_id: str = "app-1", **changes: Any) -> InternshipApplicant:
        values = {
            "applicant_id": applicant_id,
            "source": source,
            "candidate_name": "Test Applicant",
            "raw_data": {"id": applicant_id, "name": "Test Applicant"},
        }
        values.update(changes)
        return InternshipApplicant(**values)

    def test_insert_new_applicant_and_preserve_raw_data(self):
        raw = {"id": "app-1", "name": "Test Applicant", "skills": ["Python"]}
        record = self.repository.upsert(self.applicant(raw_data=raw, skills=["python"]))
        self.assertEqual(record.source, "internshala")
        self.assertEqual(record.raw_data, raw)
        self.assertEqual(record.skills, ["python"])
        self.assertIsNotNone(record.created_at)
        self.assertIsNotNone(record.updated_at)

    def test_update_same_source_applicant(self):
        first = self.repository.upsert(self.applicant(status="pending"))
        updated = self.repository.upsert(self.applicant(status="reviewing", college="Test College"))
        self.assertEqual(first.id, updated.id)
        self.assertEqual(updated.status, "reviewing")
        self.assertEqual(updated.college, "Test College")
        self.assertEqual(len(self.repository.list_all()), 1)

    def test_same_applicant_id_from_different_sources_remains_separate(self):
        self.repository.upsert(self.applicant(source="internshala", applicant_id="shared"))
        self.repository.upsert(self.applicant(source="aicte", applicant_id="shared"))
        self.assertEqual(len(self.repository.list_all()), 2)

    def test_same_name_does_not_cause_collision(self):
        self.repository.upsert(self.applicant(applicant_id="one"))
        self.repository.upsert(self.applicant(applicant_id="two"))
        self.assertEqual(len(self.repository.list_all()), 2)

    def test_missing_optional_fields_remain_none_or_empty(self):
        record = self.repository.upsert(self.applicant())
        self.assertIsNone(record.email)
        self.assertIsNone(record.college)
        self.assertEqual(record.skills, [])

    def test_ingestion_persists_normalized_applicant_and_repeated_ingestion_upserts(self):
        raw = {"id": "persisted", "student_name": "Test Applicant", "skill_tags": ["Python"]}
        response = ConnectorResponse("internshala", "list_applicants", True, data={"applicants": [raw]})
        first_service = InternshipIngestionService(
            StubConnectorManager(response), persistence_repository=self.repository, persistence_enabled=True
        )
        second_service = InternshipIngestionService(
            StubConnectorManager(response), persistence_repository=self.repository, persistence_enabled=True
        )
        self.assertEqual(len(first_service.ingest("internshala").applicants), 1)
        self.assertEqual(len(second_service.ingest("internshala").applicants), 1)
        records = self.repository.list_all()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].raw_data, raw)

    def test_batch_upsert_rolls_back_on_database_failure(self):
        valid = self.applicant(applicant_id="valid")
        invalid = self.applicant(applicant_id="invalid", candidate_name=None)
        with self.assertRaises(Exception):
            self.repository.upsert_many([valid, invalid])
        self.assertEqual(self.repository.list_all(), [])


if __name__ == "__main__":
    unittest.main()
