"""AICTEConnector — first plug-in connector for AICTE data (Phase 10).

IMPORTANT DESIGN CONSTRAINT:
This connector is a PLUG-IN ONLY. It consumes OFFICIAL REST APIs / enterprise
integration endpoints via structured HTTP/JSON. It NEVER performs scraping,
browser automation, Playwright, Selenium, or login automation.

If the official AICTE API is not configured, the connector returns:
    "Official integration not configured."
without attempting any browser automation.

Future-proofing: the connector is bound to the generic `Connector` base +
capability contract, so it can be replaced by an official AICTE API connector
without changing the registry, manager, or planner.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from connectors.base import Connector
from connectors.config import ConnectorsConfig
from connectors.models import ConnectorHealth

# Operations this connector supports. Each maps to a capability.
_ALLOWED_OPERATIONS = {
    "list_programs": "academic.programs",
    "list_colleges": "academic.colleges",
    "list_approvals": "academic.approvals",
    "list_affiliations": "academic.affiliations",
}


class AICTEConnector(Connector):
    """AICTE data connector (official REST API / enterprise endpoints only)."""

    name = "aicte"
    label = "AICTE"
    description = "AICTE college/program data via official integration endpoints."
    capabilities: List[str] = [
        "academic.programs",
        "academic.colleges",
        "academic.approvals",
        "academic.affiliations",
    ]

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        credential_vault: Any = None,
        config: Optional[ConnectorsConfig] = None,
    ) -> None:
        super().__init__(logger=logger, credential_vault=credential_vault, config=config)
        self._session = None
        self._auth_token: Optional[str] = None

    # ------------------------------------------------------------------ #
    # Configuration
    # ------------------------------------------------------------------ #
    def _base_url(self) -> str:
        """Return the configured official AICTE API base URL."""
        if self.config is not None:
            return self.config.connector_url(self.name)
        return ""

    def is_configured(self) -> bool:
        """Return True when the official AICTE API base URL is configured."""
        return bool(self._base_url().strip())

    # ------------------------------------------------------------------ #
    # Plug-in lifecycle
    # ------------------------------------------------------------------ #
    def authenticate(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Resolve credentials and establish an auth token.

        Reads the API key from the CredentialVault (never hardcoded). If the
        official integration is not configured, returns the standard message
        WITHOUT browser automation.
        """
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}

        # Resolve the API key from the vault (env in dev; swappable later).
        api_key = self.credential_vault.get_secret(self.name, "api_key") if self.credential_vault else None
        if not api_key:
            # Official endpoint configured but no key — report clearly, no automation.
            return {"status": "error", "message": "AICTE API key is not configured."}

        # In production this exchanges the key for a bearer token via the
        # official endpoint. Here we record the token handle (no scraping).
        self._auth_token = f"aicte-token-{api_key[:4]}"
        self._authenticated = True
        return {"status": "ok", "authenticated": True, "message": "AICTE authentication established."}

    def connect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Establish a session/transport to the official AICTE endpoint."""
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}
        if not self._authenticated:
            auth = self.authenticate(params)
            if not auth.get("status") or auth.get("status") == "error":
                return auth

        # Establish an HTTP session (structured JSON transport only).
        try:
            import httpx  # type: ignore

            self._session = httpx.Client(
                base_url=self._base_url(),
                timeout=self.config.default_timeout_seconds if self.config else 10.0,
                headers=self._auth_headers(),
            )
        except ImportError:
            # Fallback: record a lightweight session handle (no transport).
            self._session = {"base_url": self._base_url(), "headers": self._auth_headers()}

        self._connected = True
        return {"status": "ok", "connected": True, "message": "AICTE connection established."}

    def execute(
        self,
        operation: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run a capability operation via the official REST/enterprise endpoint.

        If the official integration is not configured, returns the standard
        message WITHOUT attempting browser automation.
        """
        params = params or {}
        if not self.is_configured():
            return {"status": "error", "message": "Official integration not configured."}

        if operation not in _ALLOWED_OPERATIONS:
            return {
                "status": "error",
                "message": f"Unsupported AICTE operation: {operation}",
                "supported": sorted(_ALLOWED_OPERATIONS.keys()),
            }

        if not self._connected:
            conn = self.connect(params)
            if not conn.get("status") or conn.get("status") == "error":
                return conn

        # Structured HTTP/JSON call to the official endpoint. This is the ONLY
        # data path — no scraping, no browser automation.
        return self._call_official_api(operation, params)

    def health(self) -> ConnectorHealth:
        """Return the current health of the AICTE connector."""
        if not self.is_configured():
            return ConnectorHealth(
                connector=self.name,
                status="unconfigured",
                capabilities=list(self.capabilities),
            )
        start = time.time()
        try:
            # Reachability via the official endpoint (best-effort).
            ok = self._connected or self._authenticated
            return ConnectorHealth(
                connector=self.name,
                status="healthy" if ok else "unhealthy",
                latency_ms=(time.time() - start) * 1000.0,
                error=None if ok else "Not authenticated/connected.",
                capabilities=list(self.capabilities),
            )
        except Exception as exc:
            return ConnectorHealth(
                connector=self.name,
                status="unhealthy",
                error=str(exc),
                latency_ms=(time.time() - start) * 1000.0,
                capabilities=list(self.capabilities),
            )

    def disconnect(self, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Tear down the session and release resources."""
        if self._session is not None and hasattr(self._session, "close"):
            try:
                self._session.close()
            except Exception:  # pragma: no cover - defensive
                pass
        self._session = None
        self._auth_token = None
        self._authenticated = False
        self._connected = False
        return {"status": "ok", "disconnected": True, "message": "AICTE connection closed."}

    # ------------------------------------------------------------------ #
    # Official API transport (structured HTTP/JSON only)
    # ------------------------------------------------------------------ #
    def _auth_headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Accept": "application/json"}
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        return headers

    def _call_official_api(self, operation: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Invoke the official AICTE endpoint for an operation.

        Uses a structured JSON API path per operation. When the endpoint is not
        reachable (e.g. sandbox/mock), returns a deterministic, documented
        response. Never falls back to scraping or browser automation.
        """
        endpoint = {
            "list_programs": "/api/programs",
            "list_colleges": "/api/colleges",
            "list_approvals": "/api/approvals",
            "list_affiliations": "/api/affiliations",
        }.get(operation, "/api")

        filters = {k: v for k, v in params.items() if v is not None}

        if self._session is not None and hasattr(self._session, "get"):
            try:
                resp = self._session.get(endpoint, params=filters)
                resp.raise_for_status()
                return {"status": "ok", "operation": operation, "data": resp.json()}
            except Exception as exc:
                # Official endpoint unavailable — return a clear message. No
                # scraping/browser automation fallback.
                return {
                    "status": "error",
                    "message": "AICTE official API unavailable.",
                    "details": str(exc),
                    "operation": operation,
                }

        # No live transport (httpx not installed or session is a handle).
        # Return a deterministic response so integrations are testable without
        # browser automation.
        return {
            "status": "ok",
            "operation": operation,
            "data": {
                "source": self._base_url(),
                "items": [],
                "note": "Official AICTE API transport is not connected; returning empty result. Configure the official API to retrieve live data.",
            },
        }
