"""ConnectorRegistry: connector discovery, catalog, and resolution (Phase 10).

The registry owns the connector lifecycle metadata:
  - Registers connector descriptors (name, capabilities, config status).
  - Provides builders to construct connector instances on demand.
  - Resolves connectors by name or by capability (for the Planner Agent).

This mirrors the MCPRegistry pattern but is connector-agnostic.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional

from connectors.base import Connector
from connectors.config import ConnectorsConfig, connectors_config


class ConnectorRegistry:
    """Single registry that the IntegrationManager and Planner Agent use.

    Single responsibility: register, discover, and resolve connectors. It does
    NOT execute connectors — that is the ConnectorManager's job.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        config: Optional[ConnectorsConfig] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.config = config or connectors_config
        # name -> builder callable (returns a Connector instance).
        self._builders: Dict[str, Callable[..., Connector]] = {}
        # name -> ConnectorDescriptor (cached metadata).
        self._descriptors: Dict[str, Dict[str, Any]] = {}

    # ------------------------------------------------------------------ #
    # Registration
    # ------------------------------------------------------------------ #
    def register(self, builder: Callable[..., Connector], name: str, **descriptor: Any) -> None:
        """Register a connector builder + descriptor metadata."""
        self._builders[name] = builder
        self._descriptors[name] = {
            "name": name,
            "label": descriptor.get("label", name),
            "description": descriptor.get("description", ""),
            "capabilities": list(descriptor.get("capabilities", [])),
            "configured": self.config.connector_configured(name),
            "source": "official_api",
        }
        self.logger.info("Registered connector: %s", name)

    def register_builtin(self) -> None:
        """Register all built-in connectors."""
        from connectors.connector_factory import _build_aicte, _build_approved_candidate_source, _build_internshala

        self.register(
            _build_aicte,
            name="aicte",
            label="AICTE",
            description="AICTE college/program data via official integration endpoints.",
            capabilities=["academic.programs", "academic.colleges", "academic.approvals", "academic.affiliations"],
        )
        self.register(
            _build_internshala,
            name="internshala",
            label="Internshala",
            description="Internship applicant data via official integration endpoints.",
            capabilities=["internship.applicants"],
        )
        self.register(
            _build_approved_candidate_source,
            name="approved_candidate_source",
            label="Approved candidate source",
            description="Client-approved official applicant integration contract (inactive until configured).",
            capabilities=["internship.applicants", "internship.applicant_sync"],
        )

    # ------------------------------------------------------------------ #
    # Discovery / Resolution
    # ------------------------------------------------------------------ #
    def list_connectors(self) -> List[Dict[str, Any]]:
        """Return descriptors for all registered connectors."""
        return [self._descriptors[name] for name in self._builders if name in self._descriptors]

    def get_descriptor(self, name: str) -> Optional[Dict[str, Any]]:
        """Return the descriptor for a connector by name."""
        return self._descriptors.get(name)

    def has_connector(self, name: str) -> bool:
        """Return True when a connector name is registered."""
        return name in self._builders

    def build(self, name: str, **kwargs: Any) -> Optional[Connector]:
        """Construct a connector instance by name (wired with shared config/vault)."""
        builder = self._builders.get(name)
        if builder is None:
            self.logger.warning("No builder for connector %s", name)
            return None
        try:
            return builder(**kwargs)
        except Exception as exc:
            self.logger.exception("Failed to build connector %s: %s", name, exc)
            return None

    def resolve_by_capability(self, capability: str) -> List[str]:
        """Return connector names that can satisfy a capability.

        Uses the config capability map; only configured connectors are returned
        so the Planner Agent never auto-selects an unconfigured connector.
        """
        candidates = self.config.connectors_for_capability(capability)
        return [name for name in candidates if self.has_connector(name) and self.config.connector_configured(name)]

    def resolve_all_capabilities(self, capabilities: List[str]) -> Dict[str, List[str]]:
        """Resolve connectors for a set of capabilities.

        Returns a mapping capability -> list of configured connector names.
        """
        result: Dict[str, List[str]] = {}
        for cap in capabilities:
            result[cap] = self.resolve_by_capability(cap)
        return result


# Module-level singleton so the whole app shares one registry.
connector_registry = ConnectorRegistry()
# Auto-register built-in connectors at import time.
connector_registry.register_builtin()
