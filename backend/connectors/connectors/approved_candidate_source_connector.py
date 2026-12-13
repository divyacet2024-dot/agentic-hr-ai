"""Inert boundary for a future client-approved applicant-data integration."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from connectors.base import Connector
from connectors.config import ConnectorsConfig
from connectors.models import ConnectorHealth


class ApprovedCandidateSourceConnector(Connector):
    """Official-integration-only stub; it intentionally performs no I/O.

    A future approved implementation may be added only after the client
    supplies a documented endpoint, authorization, and credentials.
    """
    name = "approved_candidate_source"
    label = "Approved candidate source"
    description = "Placeholder for one client-approved official applicant integration."
    capabilities: List[str] = ["internship.applicants", "internship.applicant_sync"]

    def _base_url(self) -> str:
        return self.config.connector_url(self.name) if self.config is not None else ""

    def is_configured(self) -> bool:
        api_key = self.credential_vault.get_secret(self.name, "api_key") if self.credential_vault else None
        return bool(self._base_url().strip() and api_key)

    def authenticate(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}
        return {"status": "error", "message": "Approved official integration is not available."}

    def connect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}
        return {"status": "error", "message": "Approved official integration is not available."}

    def execute(self, operation: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}
        return {"status": "error", "message": "Approved official integration is not available."}

    def health(self) -> ConnectorHealth:
        if not self.is_configured():
            return ConnectorHealth(connector=self.name, status="unconfigured", capabilities=list(self.capabilities))
        return ConnectorHealth(
            connector=self.name, status="unavailable", error="Approved official integration is not available.",
            capabilities=list(self.capabilities),
        )

    def disconnect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self._authenticated = False
        self._connected = False
        return {"status": "ok", "disconnected": True}
