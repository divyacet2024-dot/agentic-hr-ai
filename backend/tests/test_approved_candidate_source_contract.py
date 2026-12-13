"""Focused tests for the inert approved candidate-source integration contract."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.role_manager import RoleManager
from connectors.audit_logger import ConnectorAuditLogger
from connectors.config import ConnectorsConfig
from connectors.connector_manager import ConnectorManager
from connectors.connector_registry import ConnectorRegistry
from connectors.credential_vault import EnvCredentialVault
from connectors.models import ConnectorResponse
from database import Base
from services.internship.internship_integration_orchestrator import InternshipIntegrationOrchestrator
from services.internship_applicant_repository import InternshipApplicantRepository
from services.internship_ingestion_service import InternshipIngestionService


class StubManager:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def execute(self, source, operation, params=None):
        self.calls.append((source, operation))
        return self.response


class TestApprovedCandidateSourceContract(unittest.TestCase):
    def setUp(self):
        self.config = ConnectorsConfig()
        self.registry = ConnectorRegistry(config=self.config)
        self.registry.register_builtin()
        self.audit = ConnectorAuditLogger(enabled=True)
        self.vault = EnvCredentialVault()

    def test_registration_catalog_and_contract_are_safe(self):
        self.assertTrue(self.registry.has_connector("approved_candidate_source"))
        service = InternshipIntegrationOrchestrator(registry=self.registry, config=self.config, audit=self.audit)
        descriptor = service.get_source("approved_candidate_source")
        self.assertEqual(descriptor.integration_type, "unavailable")
        self.assertFalse(descriptor.enabled)
        self.assertFalse(descriptor.configured)
        contract = descriptor.integration_contract
        self.assertEqual(contract["official_api_base_url_reference"], "APPROVED_CANDIDATE_SOURCE_API_BASE_URL")
        self.assertIn("APPROVED_CANDIDATE_SOURCE_API_KEY", contract["required_credentials"])
        self.assertNotIn("api_key", contract)
        self.assertNotIn("token", contract)

    def test_unconfigured_manager_returns_standard_error_without_connector_network(self):
        manager = ConnectorManager(config=self.config, registry=self.registry, credential_vault=self.vault, audit=self.audit)
        response = manager.execute("approved_candidate_source", "list_applicants")
        self.assertFalse(response.success)
        self.assertFalse(response.configured)
        self.assertEqual(response.error, "Official integration not configured.")
        events = self.audit.get_records()
        self.assertEqual([event["event"] for event in events], ["source_configuration_checked", "integration_unavailable"])
        self.assertNotIn("APPROVED_CANDIDATE_SOURCE_API_BASE_URL", str(events))

    def test_configured_contract_remains_inert_and_returns_no_fake_records(self):
        self.config.connectors["approved_candidate_source"] = "https://client-approved.invalid"
        self.vault.set_secret("approved_candidate_source", "api_key", "test-secret")
        connector = self.registry.build("approved_candidate_source", config=self.config, credential_vault=self.vault)
        self.assertEqual(connector.execute("list_applicants")["status"], "error")
        self.assertEqual(connector.execute("list_applicants")["message"], "Approved official integration is not available.")
        content = Path(__file__).resolve().parents[1].joinpath(
            "connectors", "connectors", "approved_candidate_source_connector.py"
        ).read_text(encoding="utf-8").lower()
        for forbidden in ("httpx", "requests", "selenium", "playwright", "webdriver", "browser"):
            self.assertNotIn(forbidden, content)

    def test_generic_normalization_ingestion_deduplication_and_persistence(self):
        engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        try:
            repository = InternshipApplicantRepository(sessionmaker(bind=engine, expire_on_commit=False))
            manager = StubManager(ConnectorResponse("approved_candidate_source", "list_applicants", True, data=[
                {"applicant_id": "approved-1", "candidate_name": "Test Candidate", "skills": ["Python"]},
                {"applicant_id": "approved-1", "candidate_name": "Duplicate Candidate"},
            ]))
            ingestion = InternshipIngestionService(
                connector_manager=manager, persistence_repository=repository, persistence_enabled=True,
            )
            result = ingestion.ingest("approved_candidate_source")
            self.assertEqual((len(result.applicants), len(result.duplicates)), (1, 1))
            self.assertEqual(result.applicants[0].source, "approved_candidate_source")
            self.assertEqual(result.applicants[0].raw_data["applicant_id"], "approved-1")
            self.assertEqual(len(repository.list_all()), 1)
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()

    def test_orchestrator_rbac_and_audit_use_existing_boundaries(self):
        self.config.connectors["approved_candidate_source"] = "https://client-approved.invalid"
        self.config.connector_enabled_map["approved_candidate_source"] = True
        manager = StubManager(ConnectorResponse("approved_candidate_source", "list_applicants", True, data=[]))
        service = InternshipIntegrationOrchestrator(
            registry=self.registry, config=self.config, connector_manager=manager, audit=self.audit,
        )
        result = service.sync_applicants("approved_candidate_source", actor_id="hr-1")
        self.assertTrue(result.attempted)
        self.assertEqual(result.accepted, 0)
        event_names = [event["event"] for event in self.audit.get_records()]
        self.assertIn("internship_source_sync", event_names)
        roles = RoleManager()
        self.assertTrue(roles.has_permission("admin", "internship_integrations.sync"))
        self.assertTrue(roles.has_permission("hr_manager", "internship_integrations.view"))
        self.assertFalse(roles.has_permission("recruiter", "internship_integrations.sync"))

