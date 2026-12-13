"""Phase 3.4 tests for the metadata catalog and multi-source orchestration."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Dict

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.role_manager import RoleManager
from connectors.audit_logger import ConnectorAuditLogger
from connectors.config import ConnectorsConfig
from connectors.connector_registry import ConnectorRegistry
from connectors.models import ConnectorResponse
from services.internship.internship_integration_orchestrator import InternshipIntegrationOrchestrator


class MultiSourceManager:
    """Controlled, non-network connector boundary for orchestration tests."""
    def __init__(self, responses: Dict[str, ConnectorResponse]):
        self.responses = responses
        self.calls = []

    def execute(self, source, operation, params=None):
        self.calls.append(source)
        return self.responses[source]


class TestInternshipSourceCatalog(unittest.TestCase):
    def setUp(self):
        self.config = ConnectorsConfig()
        self.registry = ConnectorRegistry(config=self.config)
        self.registry.register_builtin()
        self.audit = ConnectorAuditLogger(enabled=True)

    def service(self, responses):
        self.manager = MultiSourceManager(responses)
        return InternshipIntegrationOrchestrator(
            registry=self.registry, config=self.config, connector_manager=self.manager, audit=self.audit,
        )

    def test_catalog_includes_current_and_disabled_future_sources(self):
        service = self.service({})
        sources = {item.source_id: item for item in service.list_sources()}
        self.assertEqual(sources["aicte"].connector_name, "aicte")
        self.assertEqual(sources["internshala"].connector_name, "internshala")
        for source in ("linkedin", "indeed", "naukri", "wellfound", "company_career_portal",
                       "university_placement_portal", "manual_file_import"):
            self.assertFalse(sources[source].configured)
            self.assertFalse(sources[source].enabled)
            self.assertFalse(sources[source].available)
            self.assertIsNotNone(sources[source].reason)

    def test_configured_capability_filtering_only_returns_eligible_sources(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        service = self.service({})
        self.assertEqual([item.source_id for item in service.list_sources_by_capability("internship.applicants")], ["internshala"])
        self.assertEqual(service.list_sources_by_capability("internship.jobs"), [])
        self.assertEqual([item.source_id for item in service.list_configured_sources()], ["internshala"])

    def test_disabled_source_is_not_executed_and_unknown_is_rejected(self):
        self.config.connectors["internshala"] = "https://approved.example.invalid"
        service = self.service({"internshala": ConnectorResponse("internshala", "list_applicants", True, data=[])})
        self.config.connector_enabled_map["internshala"] = False
        self.assertEqual(service.sync_applicants("internshala").error_code, "source_disabled")
        self.assertEqual(self.manager.calls, [])
        self.assertEqual(service.sync_applicants("missing").error_code, "unknown_source")

    def test_multi_source_partial_failure_isolated_and_audited_without_pii(self):
        # In this unit test both registered connector boundaries declare the same
        # capability; production descriptors remain unchanged.
        self.registry._descriptors["aicte"]["capabilities"] = ["internship.applicants"]
        self.config.connectors["aicte"] = "https://approved-a.example.invalid"
        self.config.connectors["internshala"] = "https://approved-b.example.invalid"
        service = self.service({
            "aicte": ConnectorResponse("aicte", "list_applicants", True, data=[
                {"applicant_id": "a-1", "candidate_name": "Candidate A", "email": "a@example.test"},
            ]),
            "internshala": ConnectorResponse("internshala", "list_applicants", False, error="safe", configured=True),
        })
        outcome = service.sync_sources(capabilities=["internship.applicants"], actor_id="hr-1")
        self.assertEqual(outcome["eligible_sources"], ["aicte", "internshala"])
        self.assertEqual((outcome["successful_sources"], outcome["failed_sources"], outcome["total_candidates"]), (1, 1, 1))
        self.assertEqual({item["source"] for item in outcome["results"]}, {"aicte", "internshala"})
        batch = self.audit.get_records()[-1]
        self.assertEqual(batch["event"], "internship_source_sync_batch")
        self.assertNotIn("email", batch)
        self.assertNotIn("candidate_name", batch)
        self.assertNotIn("a@example.test", str(batch))

    def test_source_metadata_and_rbac_never_expose_credentials(self):
        service = self.service({})
        status = service.get_source_status("internshala")
        self.assertIn("requires_credentials", status)
        self.assertNotIn("api_key", status)
        self.assertNotIn("token", status)
        roles = RoleManager()
        self.assertTrue(roles.has_permission("admin", "internship_integrations.sync"))
        self.assertTrue(roles.has_permission("hr_manager", "internship_integrations.view"))
        self.assertFalse(roles.has_permission("recruiter", "internship_integrations.view"))

    def test_catalog_and_orchestrator_have_no_network_or_browser_automation_imports(self):
        base = BACKEND_DIR / "services" / "internship"
        text = (base / "internship_source_catalog.py").read_text(encoding="utf-8").lower()
        text += (base / "internship_integration_orchestrator.py").read_text(encoding="utf-8").lower()
        for forbidden in ("selenium", "playwright", "webdriver", "requests.get", "httpx.get"):
            self.assertNotIn(forbidden, text)

