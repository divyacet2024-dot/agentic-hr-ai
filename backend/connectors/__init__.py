"""Enterprise Integration Platform (Phase 10).

Provides a generic, plug-in Connector Framework for consuming official REST
APIs / enterprise integration endpoints. All connectors are plug-in only:

  - NO scraping, browser automation, Playwright, Selenium, or login automation.
  - Credentials come from the CredentialVault (never hardcoded).
  - If an official API is unconfigured, connectors return
    "Official integration not configured." without attempting automation.

Public exports:
  - Connector (base) / ConnectorHealth / ConnectorResponse / ConnectorError ...
  - ConnectorRegistry / connector_registry
  - ConnectorManager
  - IntegrationManager / integration_manager
  - ConnectorPlanner / connector_planner
  - ConnectorConfig / connectors_config
  - CredentialVault / env_credential_vault
"""
from __future__ import annotations

from connectors.audit_logger import ConnectorAuditLogger, connector_audit_logger
from connectors.base import Connector
from connectors.config import ConnectorsConfig, connectors_config
from connectors.connector_manager import ConnectorManager
from connectors.connector_registry import ConnectorRegistry, connector_registry
from connectors.credential_vault import CredentialVault, EnvCredentialVault, env_credential_vault
from connectors.health_manager import ConnectorHealthManager
from connectors.integration_manager import IntegrationManager, integration_manager
from connectors.models import (
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorError,
    ConnectorHealth,
    ConnectorRequest,
    ConnectorResponse,
    ConnectorTimeoutError,
    ConnectorUnavailableError,
    InternshipApplicant,
)
from connectors.normalization import normalize_aicte, normalize_generic, normalize_internshala
from connectors.planner_selector import ConnectorPlanner, connector_planner
from connectors.retry_manager import ConnectorRetryManager, build_protected_call

__all__ = [
    # base
    "Connector",
    # config
    "ConnectorsConfig",
    "connectors_config",
    # creds
    "CredentialVault",
    "EnvCredentialVault",
    "env_credential_vault",
    # registry
    "ConnectorRegistry",
    "connector_registry",
    # manager
    "ConnectorManager",
    # integration
    "IntegrationManager",
    "integration_manager",
    # planner
    "ConnectorPlanner",
    "connector_planner",
    # resilience
    "ConnectorRetryManager",
    "build_protected_call",
    "ConnectorHealthManager",
    "ConnectorAuditLogger",
    "connector_audit_logger",
    # models
    "ConnectorCapability",
    "ConnectorDescriptor",
    "ConnectorHealth",
    "ConnectorRequest",
    "ConnectorResponse",
    "ConnectorError",
    "ConnectorTimeoutError",
    "ConnectorUnavailableError",
    "InternshipApplicant",
    "normalize_internshala",
    "normalize_aicte",
    "normalize_generic",
]
