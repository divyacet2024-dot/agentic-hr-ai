"""Focused unit tests for source-agnostic internship integration orchestration."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.role_manager import RoleManager
from connectors.audit_logger import ConnectorAuditLogger
from connectors.config import ConnectorsConfig
from connectors.connector_registry import ConnectorRegistry
from connectors.models import ConnectorResponse
from database import Base
from services.internship.internship_integration_orchestrator import InternshipIntegrationOrchestrator
from services.internship_applicant_repository import InternshipApplicantRepository


class StubConnectorManager:
    """Controlled connector boundary; it does not contact an external source."""
    def __init__(self, response: ConnectorResponse):
        self.response = response
        self.calls = []

    def execute(self, source: str, operation: str, params: Any = None) -> ConnectorResponse:
        self.calls.append((source, operation))
        return self.response


class TestInternshipIntegrationOrchestrator(unittest.TestCase):
    def setUp(self):
        self.config = ConnectorsConfig()
        self.registry = ConnectorRegistry(config=self.config)
        self.registry.register_builtin()
        self.audit = ConnectorAuditLogger(enabled=True)

    def make_service(self, response: ConnectorResponse, **kwargs):
        return InternshipIntegrationOrchestrator(
            registry=self.registry, config=self.config,
            connector_manager=StubConnectorManager(response), audit=self.audit, **kwargs,
        )

    def configured_response(self, data):
        return ConnectorResponse("internshala", "list_applicants", True, data=data)

    def test_source_discovery_and_file_import_fallback(self):
        service = self.make_service(self.configured_response([]))
        sources = {item.source_id: item for item in service.list_sources()}
        self.assertIn("aicte", sources)
        self.assertIn("internshala", sources)
        self.assertTrue(sources["aicte"].supports_file_import)
        self.assertFalse(sources["aicte"].supports_applicant_ingestion)
        self.assertEqual(sources["internshala"].status, "import_available")
        self.assertEqual(sources["internshala"].last_error_code, "official_integration_not_configured")

    def test_configured_capability_and_safe_status(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        descriptor = self.make_service(self.configured_response([])).get_source("internshala")
        self.assertTrue(descriptor.configured)
        self.assertTrue(descriptor.supports_api)
        self.assertEqual(descriptor.integration_type, "official_api")
        self.assertNotIn("approved.example.invalid", str(descriptor.to_dict()))

    def test_unconfigured_disabled_and_unsupported_sync_are_safe(self):
        service = self.make_service(self.configured_response([]))
        self.assertEqual(service.sync_applicants("internshala").error_code, "official_integration_not_configured")
        self.assertEqual(service.sync_applicants("aicte").error_code, "unsupported_capability")
        self.config.connector_enabled_map["internshala"] = False
        self.assertEqual(service.sync_applicants("internshala").error_code, "source_disabled")

    def test_sync_normalizes_deduplicates_and_preserves_source(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        records = [
            {"applicant_id": "one", "candidate_name": "Candidate One", "email": "one@example.test"},
            {"applicant_id": "one", "candidate_name": "Candidate One Duplicate"},
            {"applicant_id": "two", "candidate_name": "Candidate Two"},
        ]
        service = self.make_service(self.configured_response({"records": records}))
        result = service.sync_applicants("internshala", actor_id="hr-1")
        self.assertTrue(result.attempted)
        self.assertEqual((result.accepted, result.duplicates, result.rejected), (2, 1, 0))
        self.assertEqual({app.source for app in service.get_unified_applicants_for_matching()}, {"internshala"})

    def test_empty_malformed_and_connector_error_responses_are_safe(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        self.assertEqual(self.make_service(self.configured_response([])).sync_applicants("internshala").accepted, 0)
        malformed = self.make_service(self.configured_response("not-records"))
        self.assertEqual(malformed.sync_applicants("internshala").error_code, "malformed_connector_response")
        failure = self.make_service(ConnectorResponse("internshala", "list_applicants", False, error="safe", configured=True))
        self.assertEqual(failure.sync_applicants("internshala").error_code, "connector_error")

    def test_sync_all_and_atomic_persistence_boundary(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        try:
            repository = InternshipApplicantRepository(sessionmaker(bind=engine, expire_on_commit=False))
            service = self.make_service(self.configured_response([
                {"applicant_id": "one", "candidate_name": "Candidate One", "raw": "evidence"},
            ]), persistence_repository=repository, persistence_enabled=True)
            results = service.sync_all_configured_sources()
            self.assertEqual(len(results), 1)
            self.assertEqual((results[0].accepted, results[0].persisted), (1, 1))
            self.assertEqual(len(repository.list_all()), 1)
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()

    def test_audit_is_metadata_only_and_rbac_is_limited_to_hr_roles(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        service = self.make_service(self.configured_response([
            {"applicant_id": "one", "candidate_name": "Private Person", "email": "private@example.test", "phone": "123"},
        ]))
        service.sync_applicants("internshala", actor_id="manager-1")
        record = self.audit.get_records()[-1]
        self.assertEqual(record["event"], "internship_source_sync")
        self.assertNotIn("email", record)
        self.assertNotIn("phone", record)
        self.assertNotIn("candidate_name", record)
        roles = RoleManager()
        self.assertTrue(roles.has_all_permissions("admin", ["internship_integrations.view", "internship_integrations.sync"]))
        self.assertTrue(roles.has_all_permissions("hr_manager", ["internship_integrations.view", "internship_integrations.sync"]))
        self.assertFalse(roles.has_permission("recruiter", "internship_integrations.sync"))

    def test_no_portal_automation_dependencies_in_orchestrator(self):
        content = Path(__file__).resolve().parents[1].joinpath(
            "services", "internship", "internship_integration_orchestrator.py"
        ).read_text(encoding="utf-8").lower()
        for forbidden in ("selenium", "playwright", "requests", "webdriver", "browser"):
            self.assertNotIn(forbidden, content)

