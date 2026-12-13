"""Generic Connector base class for the Enterprise Integration Platform (Phase 10).

A `Connector` represents a plug-in integration to an external enterprise system
(LinkedIn, Naukri, Indeed, Gmail, Outlook, Google Calendar, Teams, Zoom, ATS,
HRMS, ERP, AICTE, etc.). Each connector:

  - declares a stable name + a set of capabilities,
  - consumes ONLY official REST APIs / enterprise integration endpoints
    (NEVER scraping, browser automation, Playwright, Selenium, or login automation),
  - resolves credentials through the injected `CredentialVault` (no hardcoding),
  - exposes the plug-in lifecycle: authenticate -> connect -> execute -> disconnect.

The framework (registry/manager/planner) depends only on this abstract contract,
so any future connector is a drop-in replacement implementing the same surface.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from connectors.models import ConnectorHealth


class Connector(ABC):
    """Abstract plug-in contract for an external enterprise connector.

    Subclasses implement `authenticate`, `connect`, `execute`, `health`, and
    `disconnect`, plus declare `name` and `capabilities`. The framework drives
    the lifecycle and never touches connector internals.
    """

    # Stable, unique connector identifier (e.g. "aicte").
    name: str = ""

    # Human-readable label.
    label: str = ""

    # Description of the integration.
    description: str = ""

    # Capabilities this connector can satisfy (e.g. ["academic.programs"]).
    capabilities: List[str] = []

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        credential_vault: Any = None,
        config: Any = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.credential_vault = credential_vault
        self.config = config
        self._connected = False
        self._authenticated = False

    # ------------------------------------------------------------------ #
    # Introspection
    # ------------------------------------------------------------------ #
    def descriptor(self) -> Dict[str, Any]:
        """Return a serializable descriptor for this connector."""
        return {
            "name": self.name,
            "label": self.label or self.name,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "configured": self.is_configured(),
            "source": "official_api",
        }

    def supports_capability(self, capability: str) -> bool:
        """Return True when this connector satisfies the given capability."""
        return capability in self.capabilities

    def is_configured(self) -> bool:
        """Return True when the official API credentials/endpoint are configured.

        Default implementation checks for a configured endpoint via the vault.
        Subclasses may override.
        """
        if self.credential_vault is None:
            return False
        return self.credential_vault.is_configured(self.name)

    # ------------------------------------------------------------------ #
    # Plug-in lifecycle (implemented by subclasses)
    # ------------------------------------------------------------------ #
    @abstractmethod
    def authenticate(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Resolve credentials and obtain an auth token/handshake.

        Must NOT hardcode credentials. Reads secrets from `self.credential_vault`.
        If the official API is not configured, returns
        {"status": "error", "message": "Official integration not configured."}
        without attempting browser automation.
        """

    @abstractmethod
    def connect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Establish a session/transport to the official endpoint."""

    @abstractmethod
    def execute(
        self,
        operation: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run a capability operation via the official REST/enterprise endpoint."""

    @abstractmethod
    def health(self) -> ConnectorHealth:
        """Return the current health status of this connector."""

    @abstractmethod
    def disconnect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Tear down the session/transport and release resources."""

    # ------------------------------------------------------------------ #
    # Convenience helpers
    # ------------------------------------------------------------------ #
    def authenticate_and_connect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run authenticate() then connect(); returns the connect result."""
        auth_result = self.authenticate(params)
        if not auth_result.get("status") or auth_result.get("status") == "error":
            return auth_result
        return self.connect(params)

    def disconnect_safe(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Disconnect, swallowing any errors (used for rollback/cleanup)."""
        try:
            return self.disconnect(params)
        except Exception as exc:  # pragma: no cover - defensive
            self.logger.warning("Connector %s disconnect error: %s", self.name, exc)
            return {"status": "error", "message": str(exc)}
