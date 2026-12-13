"""Focused unit tests for the source-agnostic internship ingestion pipeline."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from connectors.models import ConnectorResponse
from services.internship_ingestion_service import InternshipIngestionService


class StubConnectorManager:
    """Controlled connector-boundary fixture; never a production data source."""

    def __init__(self, responses: Dict[str, ConnectorResponse]) -> None:
        self.responses = responses
        self.calls: List[tuple[str, str, Dict[str, Any]]] = []

    def execute(self, source: str, operation: str, params: Dict[str, Any]) -> ConnectorResponse:
        self.calls.append((source, operation, params))
        return self.responses[source]


def response(source: str, data: Any, success: bool = True, error: str | None = None) -> ConnectorResponse:
    return ConnectorResponse(
        connector=source,
        operation="list_applicants",
        success=success,
        data=data,
        error=error,
        configured=success,
    )


class TestInternshipIngestionService(unittest.TestCase):
    def test_aicte_connector_response_flows_through_pipeline(self):
        raw = {"id": "a-1", "name": "Applicant", "programme": "MCA", "technical_skills": ["Python"]}
        service = InternshipIngestionService(StubConnectorManager({"aicte": response("aicte", {"items": [raw]})}))
        result = service.ingest("aicte")
        self.assertEqual(result.successfully_normalized, 1)
        self.assertEqual(result.applicants[0].source, "aicte")
        self.assertEqual(result.applicants[0].raw_data, raw)

    def test_internshala_connector_response_flows_through_pipeline(self):
        raw = {"id": "i-1", "student_name": "Applicant", "student_email": "applicant@example.test"}
        service = InternshipIngestionService(StubConnectorManager({"internshala": response("internshala", {"data": [raw]})}))
        result = service.ingest("internshala")
        self.assertEqual(result.total_received, 1)
        self.assertEqual(result.applicants[0].source, "internshala")
        self.assertEqual(result.applicants[0].raw_data, raw)

    def test_missing_optional_fields_remain_absent(self):
        service = InternshipIngestionService(StubConnectorManager({"partner": response("partner", [{"id": "1", "name": "Applicant"}])}))
        applicant = service.ingest("partner").applicants[0]
        self.assertIsNone(applicant.email)
        self.assertIsNone(applicant.phone)
        self.assertEqual(applicant.skills, [])

    def test_malformed_record_is_reported_without_stopping_other_records(self):
        service = InternshipIngestionService(StubConnectorManager({"partner": response("partner", [{"id": "1", "name": "Applicant"}, "invalid"])}))
        result = service.ingest("partner")
        self.assertEqual(result.successfully_normalized, 1)
        self.assertEqual(len(result.failed_records), 1)
        self.assertEqual(result.failed_records[0]["index"], 1)

    def test_unconfigured_connector_error_is_preserved(self):
        service = InternshipIngestionService(StubConnectorManager({
            "internshala": response("internshala", None, success=False, error="Official integration not configured.")
        }))
        result = service.ingest("internshala")
        self.assertEqual(result.errors[0]["code"], "connector_error")
        self.assertEqual(result.errors[0]["message"], "Official integration not configured.")

    def test_same_source_and_applicant_id_is_deduplicated(self):
        manager = StubConnectorManager({"partner": response("partner", [{"id": "same", "name": "First"}])})
        service = InternshipIngestionService(manager)
        self.assertEqual(len(service.ingest("partner").applicants), 1)
        duplicate = service.ingest("partner")
        self.assertEqual(len(duplicate.applicants), 0)
        self.assertEqual(len(duplicate.duplicates), 1)

    def test_same_name_with_different_identifiers_is_not_merged(self):
        service = InternshipIngestionService(StubConnectorManager({
            "partner": response("partner", [{"id": "one", "name": "Same Name"}, {"id": "two", "name": "Same Name"}])
        }))
        result = service.ingest("partner")
        self.assertEqual(len(result.applicants), 2)

    def test_different_sources_with_same_name_are_not_merged(self):
        manager = StubConnectorManager({
            "aicte": response("aicte", [{"id": "one", "name": "Same Name"}]),
            "internshala": response("internshala", [{"id": "one", "student_name": "Same Name"}]),
        })
        service = InternshipIngestionService(manager)
        service.ingest("aicte")
        result = service.ingest("internshala")
        self.assertEqual(len(result.applicants), 1)
        self.assertEqual(len(service.get_collection()), 2)

    def test_empty_connector_response_is_successful_with_no_applicants(self):
        service = InternshipIngestionService(StubConnectorManager({"partner": response("partner", {"items": []})}))
        result = service.ingest("partner")
        self.assertEqual(result.total_received, 0)
        self.assertEqual(result.applicants, [])
        self.assertEqual(result.errors, [])

    def test_pipeline_is_source_agnostic(self):
        manager = StubConnectorManager({"future-source": response("future-source", [{"id": "x", "name": "Applicant"}])})
        service = InternshipIngestionService(manager)
        result = service.ingest("future-source", operation="custom_applicant_operation", params={"page": 1})
        self.assertEqual(result.applicants[0].source, "future-source")
        self.assertEqual(manager.calls, [("future-source", "custom_applicant_operation", {"page": 1})])


if __name__ == "__main__":
    unittest.main()
