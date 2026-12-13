"""Unit + integration tests for the Enterprise Integration Platform (Phase 10).

Covers:
  - Generic Connector base contract.
  - ConnectorRegistry registration/resolution.
  - CredentialVault interface (env-backed).
  - ConnectorManager lifecycle + execution.
  - IntegrationManager + ConnectorPlanner auto-selection.
  - AICTEConnector plug-in lifecycle (authenticate/connect/execute/health/disconnect).
  - "Official integration not configured." behavior when unconfigured.
  - No scraping/browser automation (official REST/JSON only).
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from connectors.config import ConnectorsConfig
from connectors.connector_manager import ConnectorManager
from connectors.connector_registry import ConnectorRegistry
from connectors.credential_vault import EnvCredentialVault
from connectors.integration_manager import IntegrationManager
from connectors.planner_selector import ConnectorPlanner


class ConnectorsConfigFixtures:
    """Helper to build a config with a configurable AICTE base URL."""

    @staticmethod
    def build(aicte_url: str = "") -> ConnectorsConfig:
        cfg = ConnectorsConfig()
        cfg.connectors["aicte"] = aicte_url
        return cfg


class TestConnectorRegistry(unittest.TestCase):
    def test_registry_registers_builtin(self):
        registry = ConnectorRegistry()
        registry.register_builtin()
        self.assertTrue(registry.has_connector("aicte"))
        descriptors = registry.list_connectors()
        self.assertTrue(any(d["name"] == "aicte" for d in descriptors))

    def test_resolve_by_capability_configured_only(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="https://aicte.example.com")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        connectors = registry.resolve_by_capability("academic.programs")
        self.assertIn("aicte", connectors)

    def test_resolve_by_capability_unconfigured(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        connectors = registry.resolve_by_capability("academic.programs")
        self.assertNotIn("aicte", connectors)


class TestCredentialVault(unittest.TestCase):
    def test_env_vault_get_secret(self):
        vault = EnvCredentialVault()
        vault.set_secret("aicte", "api_key", "test-key-123")
        self.assertEqual(vault.get_secret("aicte", "api_key"), "test-key-123")

    def test_env_vault_derives_env_name(self):
        orig = os.getenv("AICTE_API_KEY")
        os.environ["AICTE_API_KEY"] = "env-key"
        try:
            vault = EnvCredentialVault()
            self.assertEqual(vault.get_secret("aicte", "api_key"), "env-key")
        finally:
            if orig is None:
                os.environ.pop("AICTE_API_KEY", None)
            else:
                os.environ["AICTE_API_KEY"] = orig


class TestAICTEConnector(unittest.TestCase):
    def test_authenticate_unconfigured_returns_not_configured(self):
        """Unconfigured official API must NOT attempt automation; returns the
        standard 'Official integration not configured.' message."""
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        vault = EnvCredentialVault()
        from connectors.connectors.aicte_connector import AICTEConnector

        conn = AICTEConnector(credential_vault=vault, config=cfg)
        result = conn.authenticate()
        self.assertEqual(result.get("status"), "error")
        self.assertEqual(result.get("message"), "Official integration not configured.")

    def test_execute_unconfigured_returns_not_configured(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        vault = EnvCredentialVault()
        from connectors.connectors.aicte_connector import AICTEConnector

        conn = AICTEConnector(credential_vault=vault, config=cfg)
        result = conn.execute("list_programs", {})
        self.assertEqual(result.get("message"), "Official integration not configured.")

    def test_execute_authenticates_when_configured(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="https://aicte.example.com/api")
        vault = EnvCredentialVault()
        vault.set_secret("aicte", "api_key", "test-key")
        from connectors.connectors.aicte_connector import AICTEConnector

        conn = AICTEConnector(credential_vault=vault, config=cfg)
        auth = conn.authenticate()
        self.assertEqual(auth.get("status"), "ok")
        self.assertTrue(conn._authenticated)

    def test_configured_connect_execute_health_disconnect(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="https://aicte.example.com/api")
        vault = EnvCredentialVault()
        vault.set_secret("aicte", "api_key", "test-key")
        from connectors.connectors.aicte_connector import AICTEConnector

        conn = AICTEConnector(credential_vault=vault, config=cfg)
        # authenticate
        auth = conn.authenticate()
        self.assertEqual(auth.get("status"), "ok")
        # connect
        conn_res = conn.connect()
        self.assertEqual(conn_res.get("status"), "ok")
        # Force the deterministic offline transport path (no live HTTP client)
        # so the test never makes a real network call. The connector's design
        # returns a stable empty result here — no scraping/browser automation.
        conn._session = None
        # execute (official JSON transport; no scraping)
        result = conn.execute("list_programs", {"state": "KA"})
        self.assertEqual(result.get("status"), "ok")
        self.assertIn("data", result)
        # health
        health = conn.health()
        self.assertEqual(health.status, "healthy")
        # disconnect
        disc = conn.disconnect()
        self.assertEqual(disc.get("status"), "ok")

    def test_unsupported_operation(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="https://aicte.example.com/api")
        vault = EnvCredentialVault()
        from connectors.connectors.aicte_connector import AICTEConnector

        conn = AICTEConnector(credential_vault=vault, config=cfg)
        result = conn.execute("scrape_pages", {})
        self.assertEqual(result.get("status"), "error")
        self.assertIn("Unsupported", result.get("message", ""))


class TestConnectorManager(unittest.TestCase):
    def test_execute_unconfigured_returns_standard_message(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        mgr = ConnectorManager(config=cfg, registry=registry)
        response = mgr.execute("aicte", "list_programs", {})
        self.assertFalse(response.success)
        self.assertEqual(response.error, "Official integration not configured.")
        self.assertFalse(response.configured)

    def test_execute_unknown_connector(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="https://aicte.example.com")
        registry = ConnectorRegistry(config=cfg)
        mgr = ConnectorManager(config=cfg, registry=registry)
        response = mgr.execute("unknown", "list_programs", {})
        self.assertFalse(response.success)

    def test_health_aggregates(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        mgr = ConnectorManager(config=cfg, registry=registry)
        health = mgr.health()
        self.assertIn("connectors", health)
        self.assertIn("audit", health)


class TestIntegrationManagerAndPlanner(unittest.TestCase):
    def test_planner_selects_connector_automatically(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="https://aicte.example.com")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        manager = ConnectorManager(config=cfg, registry=registry)
        im = IntegrationManager(config=cfg, registry=registry, manager=manager)
        planner = ConnectorPlanner(config=cfg, registry=registry)

        plan = planner.plan({"intent": "List approved AICTE colleges"})
        self.assertIn("academic.colleges", plan["plan"])
        self.assertIn("aicte", plan["selected"])

        # capability-driven selection
        selected = im.select_connectors(["academic.programs"])
        self.assertIn("academic.programs", selected)
        self.assertIn("aicte", selected["academic.programs"])

    def test_planner_unavailable_when_unconfigured(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        planner = ConnectorPlanner(config=cfg, registry=registry)
        plan = planner.plan({"capabilities": ["academic.programs"]})
        self.assertIn("academic.programs", plan["unavailable"])

    def test_execute_for_capability_not_configured(self):
        cfg = ConnectorsConfigFixtures.build(aicte_url="")
        registry = ConnectorRegistry(config=cfg)
        registry.register_builtin()
        manager = ConnectorManager(config=cfg, registry=registry)
        im = IntegrationManager(config=cfg, registry=registry, manager=manager)
        response = im.execute_for_capability("academic.programs", "list_programs")
        self.assertFalse(response.success)
        self.assertEqual(response.error, "Official integration not configured.")


if __name__ == "__main__":
    unittest.main()
