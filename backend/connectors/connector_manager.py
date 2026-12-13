"""ConnectorManager: connector lifecycle + execution (Phase 10).

Owns the plug-in lifecycle for connectors:
  - builds connector instances via the factory,
  - runs authenticate -> connect -> execute -> disconnect,
  - enforces timeout + retry via the protected call,
  - records audit logging and aggregates health.

Single responsibility: orchestrate connector execution and monitoring.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from connectors.audit_logger import ConnectorAuditLogger, connector_audit_logger
from connectors.base import Connector
from connectors.config import ConnectorsConfig, connectors_config
from connectors.connector_registry import ConnectorRegistry, connector_registry
from connectors.credential_vault import EnvCredentialVault, env_credential_vault
from connectors.health_manager import ConnectorHealthManager
from connectors.models import (
    ConnectorError,
    ConnectorHealth,
    ConnectorResponse,
    ConnectorUnavailableError,
)
from connectors.retry_manager import build_protected_call


class ConnectorManager:
    """Lifecycle + execution manager for connectors.

    Single responsibility: orchestrate connector execution and health.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        config: Optional[ConnectorsConfig] = None,
        registry: Optional[ConnectorRegistry] = None,
        credential_vault: Any = None,
        audit: Optional[ConnectorAuditLogger] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.config = config or connectors_config
        self.registry = registry or connector_registry
        self.vault = credential_vault or env_credential_vault
        self.audit = audit or connector_audit_logger
        self.health_manager = ConnectorHealthManager(
            logger=self.logger,
            timeout_seconds=self.config.health_timeout_seconds,
        )
        # name -> live connector instance (for reuse across calls).
        self._instances: Dict[str, Connector] = {}

    # ------------------------------------------------------------------ #
    # Build / lifecycle helpers
    # ------------------------------------------------------------------ #
    def get_connector(self, name: str) -> Optional[Connector]:
        """Return a (cached) connector instance, building it if needed."""
        if name not in self._instances:
            connector = self.registry.build(name, logger=self.logger, config=self.config, credential_vault=self.vault)
            if connector is None:
                return None
            self._instances[name] = connector
        return self._instances[name]

    def unconfigured_response(self, name: str, operation: str) -> ConnectorResponse:
        """Return the standard 'not configured' response (no browser automation)."""
        return ConnectorResponse(
            connector=name,
            operation=operation,
            success=False,
            error="Official integration not configured.",
            configured=False,
        )

    # ------------------------------------------------------------------ #
    # Execution
    # ------------------------------------------------------------------ #
    def execute(self, name: str, operation: str, params: Optional[Dict[str, Any]] = None) -> ConnectorResponse:
        """Run a connector operation with the full lifecycle + resilience.

        Returns a `ConnectorResponse` (never raises for expected failures).
        When the official API is not configured, returns the standard
        "Official integration not configured." response.
        """
        params = params or {}
        if not self.config.connector_configured(name):
            self.audit.log_source_configuration_checked(source=name, configured=False)
            self.audit.log_integration_unavailable(
                source=name, operation=operation, error_code="official_integration_not_configured"
            )
            self.logger.info("Connector %s not configured; skipping execution.", name)
            return self.unconfigured_response(name, operation)
        self.audit.log_source_configuration_checked(source=name, configured=True)

        connector = self.get_connector(name)
        if connector is None:
            return ConnectorResponse(
                connector=name,
                operation=operation,
                success=False,
                error=f"Unknown connector: {name}",
            )

        request_id = uuid.uuid4().hex
        self.audit.log_request(name, operation, params, request_id=request_id)
        start = time.time()

        protected_call = build_protected_call(
            connector,
            logger=self.logger,
            config=self.config,
        )

        try:
            # Ensure we are authenticated + connected before executing.
            if not connector._authenticated:
                auth = connector.authenticate(params)
                if not auth.get("status") or auth.get("status") == "error":
                    if auth.get("message") == "Official integration not configured.":
                        self.audit.log_integration_unavailable(
                            source=name, operation=operation, error_code="official_integration_not_configured"
                        )
                    return self._response_from_error(name, operation, start, request_id, auth.get("message", "Authentication failed"))
                connector._authenticated = True
            if not connector._connected:
                conn = connector.connect(params)
                if not conn.get("status") or conn.get("status") == "error":
                    return self._response_from_error(name, operation, start, request_id, conn.get("message", "Connection failed"))
                connector._connected = True

            result = protected_call(operation, params)
            duration_ms = (time.time() - start) * 1000.0
            response = ConnectorResponse(
                connector=name,
                operation=operation,
                success=True,
                data=result,
                duration_ms=duration_ms,
            )
            self.audit.log_response(name, operation, request_id, True, duration_ms)
            return response
        except ConnectorError as exc:
            duration_ms = (time.time() - start) * 1000.0
            self.audit.log_response(name, operation, request_id, False, duration_ms, error=exc.message)
            return ConnectorResponse(
                connector=name,
                operation=operation,
                success=False,
                error=exc.message,
                duration_ms=duration_ms,
            )
        except Exception as exc:  # pragma: no cover - defensive
            duration_ms = (time.time() - start) * 1000.0
            self.logger.exception("Connector %s operation %s failed: %s", name, operation, exc)
            self.audit.log_response(name, operation, request_id, False, duration_ms, error=str(exc))
            return ConnectorResponse(
                connector=name,
                operation=operation,
                success=False,
                error=str(exc),
                duration_ms=duration_ms,
            )

    def _response_from_error(
        self,
        name: str,
        operation: str,
        start: float,
        request_id: str,
        message: str,
    ) -> ConnectorResponse:
        """Build an error response from an auth/connect failure."""
        duration_ms = (time.time() - start) * 1000.0
        self.audit.log_response(name, operation, request_id, False, duration_ms, error=message)
        return ConnectorResponse(
            connector=name,
            operation=operation,
            success=False,
            error=message,
            duration_ms=duration_ms,
        )

    # ------------------------------------------------------------------ #
    # Health
    # ------------------------------------------------------------------ #
    def health(self) -> Dict[str, Any]:
        """Run health checks across all registered connectors."""
        health_fns: Dict[str, Any] = {}
        for descriptor in self.registry.list_connectors():
            name = descriptor["name"]
            connector = self.get_connector(name)
            if connector is not None:
                health_fns[name] = connector.health

        results = self.health_manager.check_all(health_fns)
        return {
            "status": self.health_manager.overall_status(results),
            "connectors": self.health_manager.to_dicts(results),
            "audit": self.audit.summary(),
        }

    def dispose(self, name: str) -> None:
        """Disconnect + remove a connector instance."""
        connector = self._instances.pop(name, None)
        if connector is not None:
            connector.disconnect_safe()
