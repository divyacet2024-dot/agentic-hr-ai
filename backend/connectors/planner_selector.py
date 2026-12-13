"""ConnectorPlanner: capability-driven connector selection for the Planner Agent (Phase 10).

The Planner Agent (or any orchestrator) uses `ConnectorPlanner` to automatically
choose the correct connector(s) for a user request based on the capabilities the
request requires. Selection is entirely config + capability driven — no
hardcoding of connector names in the planner.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from connectors.config import ConnectorsConfig, connectors_config
from connectors.connector_registry import ConnectorRegistry, connector_registry


class ConnectorPlanner:
    """Selects connectors automatically for a set of required capabilities.

    Single responsibility: capability -> connector selection.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        config: Optional[ConnectorsConfig] = None,
        registry: Optional[ConnectorRegistry] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.config = config or connectors_config
        self.registry = registry or connector_registry

    def required_capabilities(self, request: Dict[str, Any]) -> List[str]:
        """Derive the required capabilities from a user/planner request.

        The request may carry an explicit `capabilities` list, or a natural-text
        `intent` that maps to capabilities via the config capability map.
        """
        capabilities = request.get("capabilities")
        if isinstance(capabilities, list) and capabilities:
            return [str(c) for c in capabilities]

        intent = str(request.get("intent", "") or request.get("query", "")).lower()
        # Simple keyword-based capability inference (extensible).
        inferred: List[str] = []
        if "college" in intent or "institute" in intent or "aicte" in intent:
            inferred.append("academic.colleges")
        if "program" in intent or "course" in intent or "approval" in intent:
            inferred.append("academic.programs")
        if "approval" in intent:
            inferred.append("academic.approvals")
        if "affiliation" in intent:
            inferred.append("academic.affiliations")
        return inferred

    def plan(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """Produce an integration plan for the request.

        Returns:
          {
            "capabilities": [...],
            "plan": { capability: [connector_names...] },
            "selected": [connector_names selected for execution...],
            "unavailable": [capabilities with no configured connector...],
          }
        """
        capabilities = self.required_capabilities(request)
        if not capabilities:
            capabilities = self.config.capability_map.keys()

        plan: Dict[str, List[str]] = {}
        unavailable: List[str] = []
        for cap in capabilities:
            connectors = self.registry.resolve_by_capability(cap)
            plan[cap] = connectors
            if not connectors:
                unavailable.append(cap)

        # Deterministic, deduplicated selection of connectors to execute.
        selected: List[str] = []
        for connectors in plan.values():
            for name in connectors:
                if name not in selected:
                    selected.append(name)

        return {
            "capabilities": capabilities,
            "plan": plan,
            "selected": selected,
            "unavailable": unavailable,
        }


# Module-level singleton for reuse.
connector_planner = ConnectorPlanner()
