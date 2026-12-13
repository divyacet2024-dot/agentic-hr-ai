"""IntegrationManager: top-level façade for the Planner Agent (Phase 10).

This is the single entry point the Planner Agent (and any other consumer) uses
to interact with external enterprise integrations. It:

  - auto-selects connectors by required capabilities,
  - runs the full authenticate -> connect -> execute lifecycle,
  - aggregates health and connector catalogs,
  - never exposes credentials or implementation details.

It composes the ConnectorRegistry + ConnectorManager but does NOT modify any
existing service (WorkflowManager, AgentOrchestrator, RAG, MCP, etc.).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from connectors.config import ConnectorsConfig, connectors_config
from connectors.connector_manager import ConnectorManager
from connectors.connector_registry import ConnectorRegistry, connector_registry
from connectors.models import ConnectorResponse


class IntegrationManager:
    """Façade for enterprise integrations used by the Planner Agent.

    Single responsibility: present a clean capability-driven integration API.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        config: Optional[ConnectorsConfig] = None,
        registry: Optional[ConnectorRegistry] = None,
        manager: Optional[ConnectorManager] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.config = config or connectors_config
        self.registry = registry or connector_registry
        self.manager = manager or ConnectorManager(
            logger=self.logger,
            config=self.config,
            registry=self.registry,
        )

    # ------------------------------------------------------------------ #
    # Catalog / resolution
    # ------------------------------------------------------------------ #
    def list_connectors(self) -> List[Dict[str, Any]]:
        """Return the catalog of registered connectors."""
        return self.registry.list_connectors()

    def list_capabilities(self) -> List[str]:
        """Return all known capabilities."""
        return sorted({cap for caps in self.config.capability_map.values() for cap in caps})

    def select_connectors(self, capabilities: List[str]) -> Dict[str, List[str]]:
        """Auto-select connectors for the required capabilities.

        Returns a mapping capability -> list of configured connector names.
        This is what the Planner Agent uses to choose connectors automatically
        based on the user's request — no hardcoding.
        """
        return self.registry.resolve_all_capabilities(capabilities)

    # ------------------------------------------------------------------ #
    # Execution
    # ------------------------------------------------------------------ #
    def execute(
        self,
        connector: str,
        operation: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> ConnectorResponse:
        """Execute a single operation on a named connector."""
        return self.manager.execute(connector, operation, params)

    def execute_for_capability(
        self,
        capability: str,
        operation: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> ConnectorResponse:
        """Execute an operation on the auto-selected connector for a capability.

        If more than one connector satisfies the capability, the first configured
        one is chosen (deterministic). Returns the standard not-configured
        response when none is available.
        """
        connectors = self.registry.resolve_by_capability(capability)
        if not connectors:
            return ConnectorResponse(
                connector="none",
                operation=operation,
                success=False,
                error="Official integration not configured.",
                configured=False,
            )
        return self.manager.execute(connectors[0], operation, params)

    # ------------------------------------------------------------------ #
    # Health
    # ------------------------------------------------------------------ #
    def health(self) -> Dict[str, Any]:
        """Return health across all connectors + audit summary."""
        return self.manager.health()

    def credits_status(self) -> Dict[str, Any]:
        """Return a config snapshot (no secrets) for diagnostics."""
        return self.config.to_dict()


# Module-level singleton so the whole app shares one integration manager.
integration_manager = IntegrationManager()
