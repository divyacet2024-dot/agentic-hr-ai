"""Enterprise Credential Vault interface for the Integration Platform (Phase 10).

The framework depends only on the `CredentialVault` interface so secrets can be
sourced from environment variables today and swapped to a real Vault/KMS/secret
manager later without changing any connector. No connector ever hardcodes
credentials.
"""
from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class CredentialVault(ABC):
    """Abstract contract for retrieving and managing connector secrets."""

    @abstractmethod
    def get_secret(self, connector: str, key: str, default: Any = None) -> Any:
        """Return a secret for a connector by key (or the default)."""

    @abstractmethod
    def set_secret(self, connector: str, key: str, value: Any) -> None:
        """Store a secret for a connector by key."""

    @abstractmethod
    def rotate_secret(self, connector: str, key: str, value: Any) -> None:
        """Rotate a connector secret to a new value."""

    @abstractmethod
    def is_configured(self, connector: str) -> bool:
        """Return True when the connector has the minimum required secrets."""


class EnvCredentialVault(CredentialVault):
    """Environment-variable-backed credential vault.

    Looks up secrets by an env var name derived from the connector + key:
      `get_secret("aicte", "api_key")` -> env var `AICTE_API_KEY`.
    In-memory overrides are supported for testing/rotation.
    """

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self._overrides: Dict[str, Any] = {}

    def _env_name(self, connector: str, key: str) -> str:
        """Derive an env var name from connector + key."""
        return f"{connector.upper().replace('-', '_')}_{key.upper()}"

    def get_secret(self, connector: str, key: str, default: Any = None) -> Any:
        override_key = f"{connector}:{key}"
        if override_key in self._overrides:
            return self._overrides[override_key]
        return os.getenv(self._env_name(connector, key), default)

    def set_secret(self, connector: str, key: str, value: Any) -> None:
        self._overrides[f"{connector}:{key}"] = value

    def rotate_secret(self, connector: str, key: str, value: Any) -> None:
        self._overrides[f"{connector}:{key}"] = value

    def is_configured(self, connector: str) -> bool:
        """A connector is configured when its API base URL is present.

        The base URL is the minimal requirement for an official integration.
        """
        from connectors.config import connectors_config

        return connectors_config.connector_configured(connector)


# Module-level singleton so the whole app shares one vault.
env_credential_vault = EnvCredentialVault()
