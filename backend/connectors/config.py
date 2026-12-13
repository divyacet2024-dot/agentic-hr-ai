"""Central configuration for the Enterprise Integration Platform (Phase 10).

All connector endpoints, capability mappings, timeouts, and retry counts live
here so they can be tuned from a single file without touching connector logic.
NO credentials are stored here — secrets are resolved through the CredentialVault.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List


class ConnectorsConfig:
    """Configuration singleton for the connector framework."""

    def __init__(self) -> None:
        # Global default timeout (seconds) for any single connector operation.
        self.default_timeout_seconds: float = float(
            os.getenv("CONNECTOR_DEFAULT_TIMEOUT_SECONDS", "10")
        )

        # Default number of attempts for retry (1 = no retry).
        self.default_retries: int = int(os.getenv("CONNECTOR_DEFAULT_RETRIES", "3"))

        # Base backoff (seconds) for exponential backoff between retries.
        self.retry_base_backoff_seconds: float = float(
            os.getenv("CONNECTOR_RETRY_BASE_BACKOFF_SECONDS", "0.5")
        )

        # Health check timeout (seconds) per connector.
        self.health_timeout_seconds: float = float(
            os.getenv("CONNECTOR_HEALTH_TIMEOUT_SECONDS", "3")
        )

        # When true, every connector request/response is logged via the audit logger.
        self.enable_connector_logging: bool = (
            os.getenv("ENABLE_CONNECTOR_LOGGING", "true").lower() == "true"
        )

        # Registered connector -> official API base URL (empty = not configured).
        # When a connector has no base URL, calling execute returns
        # "Official integration not configured." (no browser automation).
        self.connectors: Dict[str, str] = {
            "aicte": os.getenv("AICTE_API_BASE_URL", ""),
            "internshala": os.getenv("INTERNSHALA_API_BASE_URL", ""),
            "approved_candidate_source": os.getenv("APPROVED_CANDIDATE_SOURCE_API_BASE_URL", ""),
        }

        # Generic source enablement: disabled sources remain discoverable but
        # are never synchronized. This contains no credentials or endpoints.
        self.connector_enabled_map: Dict[str, bool] = {
            name: os.getenv(f"CONNECTOR_{name.upper()}_ENABLED", "true").lower() == "true"
            for name in self.connectors
        }
        # A contract-only source is opt-in even if an endpoint appears later.
        self.connector_enabled_map["approved_candidate_source"] = (
            os.getenv("CONNECTOR_APPROVED_CANDIDATE_SOURCE_ENABLED", "false").lower() == "true"
        )

        # Capability -> connector names that may satisfy it.
        self.capability_map: Dict[str, List[str]] = {
            "academic.programs": ["aicte"],
            "academic.colleges": ["aicte"],
            "academic.approvals": ["aicte"],
            "academic.affiliations": ["aicte"],
            "internship.applicants": ["internshala"],
            "internship.applicant_sync": ["approved_candidate_source"],
        }

    def connector_url(self, name: str) -> str:
        """Return the configured base URL for a connector (may be empty)."""
        return self.connectors.get(name, "")

    def connector_configured(self, name: str) -> bool:
        """Return True when a connector has a configured official API base URL."""
        return bool(self.connector_url(name).strip())

    def connector_enabled(self, name: str) -> bool:
        """Return whether a registered connector is enabled for orchestration."""
        return self.connector_enabled_map.get(name, True)

    def connectors_for_capability(self, capability: str) -> List[str]:
        """Return the connector names registered for a capability."""
        return list(self.capability_map.get(capability, []))

    def to_dict(self) -> Dict[str, Any]:
        """Return a serializable snapshot (no secrets)."""
        return {
            "default_timeout_seconds": self.default_timeout_seconds,
            "default_retries": self.default_retries,
            "retry_base_backoff_seconds": self.retry_base_backoff_seconds,
            "health_timeout_seconds": self.health_timeout_seconds,
            "enable_connector_logging": self.enable_connector_logging,
            "connectors": {name: (url or "") for name, url in self.connectors.items()},
            "connector_enabled": dict(self.connector_enabled_map),
            "capability_map": self.capability_map,
        }


# Module-level singleton so the whole app shares one configuration.
connectors_config = ConnectorsConfig()
