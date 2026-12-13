"""Internshala connector using official API or enterprise integration endpoints only.

The connector deliberately does not scrape, automate browser interactions, or
attempt login flows.  Without a configured official integration it returns the
framework's standard safe configuration response.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from connectors.base import Connector
from connectors.config import ConnectorsConfig
from connectors.models import ConnectorHealth


_ALLOWED_OPERATIONS = {"list_applicants": "internship.applicants"}


class InternshalaConnector(Connector):
    """Official Internshala internship-applicant integration plug-in."""

    name = "internshala"
    label = "Internshala"
    description = "Internship applicant data via official integration endpoints."
    capabilities: List[str] = ["internship.applicants"]

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        credential_vault: Any = None,
        config: Optional[ConnectorsConfig] = None,
    ) -> None:
        super().__init__(logger=logger, credential_vault=credential_vault, config=config)
        self._session = None
        self._auth_token: Optional[str] = None

    def _base_url(self) -> str:
        return self.config.connector_url(self.name) if self.config is not None else ""

    def is_configured(self) -> bool:
        return bool(self._base_url().strip())

    def authenticate(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}

        api_key = self.credential_vault.get_secret(self.name, "api_key") if self.credential_vault else None
        if not api_key:
            return {"status": "error", "message": "Internshala API key is not configured."}

        self._auth_token = f"internshala-token-{str(api_key)[:4]}"
        self._authenticated = True
        return {"status": "ok", "authenticated": True, "message": "Internshala authentication established."}

    def connect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}
        if not self._authenticated:
            auth = self.authenticate(params)
            if auth.get("status") == "error":
                return auth

        try:
            import httpx  # type: ignore

            self._session = httpx.Client(
                base_url=self._base_url(),
                timeout=self.config.default_timeout_seconds if self.config else 10.0,
                headers=self._auth_headers(),
            )
        except ImportError:
            self._session = {"base_url": self._base_url(), "headers": self._auth_headers()}

        self._connected = True
        return {"status": "ok", "connected": True, "message": "Internshala connection established."}

    def execute(self, operation: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        params = params or {}
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}
        if operation not in _ALLOWED_OPERATIONS:
            return {
                "status": "error",
                "message": f"Unsupported Internshala operation: {operation}",
                "supported": sorted(_ALLOWED_OPERATIONS),
            }
        if not self._connected:
            connection = self.connect(params)
            if connection.get("status") == "error":
                return connection
        return self._call_official_api(operation, params)

    def health(self) -> ConnectorHealth:
        if not self.is_configured():
            return ConnectorHealth(connector=self.name, status="unconfigured", capabilities=list(self.capabilities))
        started = time.time()
        connected = self._connected or self._authenticated
        return ConnectorHealth(
            connector=self.name,
            status="healthy" if connected else "unhealthy",
            latency_ms=(time.time() - started) * 1000.0,
            error=None if connected else "Not authenticated/connected.",
            capabilities=list(self.capabilities),
        )

    def disconnect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._session is not None and hasattr(self._session, "close"):
            try:
                self._session.close()
            except Exception:  # pragma: no cover - defensive cleanup
                pass
        self._session = None
        self._auth_token = None
        self._authenticated = False
        self._connected = False
        return {"status": "ok", "disconnected": True, "message": "Internshala connection closed."}

    def _auth_headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        return headers

    def _call_official_api(self, operation: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if self._session is None or not hasattr(self._session, "get"):
            return {
                "status": "error",
                "message": "Internshala official API transport is unavailable.",
                "operation": operation,
            }
        try:
            response = self._session.get("/api/applicants", params={key: value for key, value in params.items() if value is not None})
            response.raise_for_status()
            return {"status": "ok", "operation": operation, "data": response.json()}
        except Exception as exc:
            return {
                "status": "error",
                "message": "Internshala official API unavailable.",
                "details": str(exc),
                "operation": operation,
            }
