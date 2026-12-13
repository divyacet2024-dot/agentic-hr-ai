"""Safe, non-secret contract for an approved candidate-data integration."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class SourceIntegrationContract:
    """Metadata required before a connector may use an approved integration.

    ``official_api_base_url_reference`` and credential names identify
    environment/vault configuration keys; values are never stored here.
    """
    source_id: str
    display_name: str
    integration_type: str
    official_api_base_url_reference: str
    required_credentials: List[str] = field(default_factory=list)
    supported_capabilities: List[str] = field(default_factory=list)
    enabled: bool = False
    configured: bool = False
    authorization_status: str = "not_authorized"
    notes: str = ""
    health_status: str = "unconfigured"

    def to_dict(self) -> Dict[str, object]:
        return {
            "source_id": self.source_id,
            "display_name": self.display_name,
            "integration_type": self.integration_type,
            "official_api_base_url_reference": self.official_api_base_url_reference,
            "required_credentials": list(self.required_credentials),
            "supported_capabilities": list(self.supported_capabilities),
            "enabled": self.enabled,
            "configured": self.configured,
            "authorization_status": self.authorization_status,
            "notes": self.notes,
            "health_status": self.health_status,
        }
