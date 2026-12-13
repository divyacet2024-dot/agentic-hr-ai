"""Protocol dataclasses for the Enterprise Integration Platform (Phase 10).

These define the structured contract shared across the connector framework:
registry, manager, factory, retry manager, health manager, and audit logger.
They mirror the MCP layer's protocol style but are connector-agnostic.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ConnectorCapability:
    """A named capability a connector can satisfy (e.g. 'academic.programs')."""

    name: str
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "description": self.description}


@dataclass
class ConnectorDescriptor:
    """Metadata describing a registered connector (name, type, capabilities)."""

    name: str
    label: str = ""
    description: str = ""
    capabilities: List[str] = field(default_factory=list)
    configured: bool = False
    source: str = "official_api"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label or self.name,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "configured": self.configured,
            "source": self.source,
        }


@dataclass
class ConnectorRequest:
    """A single connector execution request."""

    connector: str
    operation: str
    params: Dict[str, Any] = field(default_factory=dict)
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connector": self.connector,
            "operation": self.operation,
            "request_id": self.request_id,
            "timestamp": self.timestamp,
        }


@dataclass
class ConnectorResponse:
    """A structured result from a connector execution."""

    connector: str
    operation: str
    success: bool
    data: Any = None
    error: Optional[str] = None
    duration_ms: float = 0.0
    configured: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connector": self.connector,
            "operation": self.operation,
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "duration_ms": round(self.duration_ms, 2),
            "configured": self.configured,
        }


@dataclass
class ConnectorHealth:
    """Health status of a single connector."""

    connector: str
    status: str  # "healthy" | "unhealthy" | "unconfigured"
    latency_ms: float = 0.0
    error: Optional[str] = None
    capabilities: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connector": self.connector,
            "status": self.status,
            "latency_ms": round(self.latency_ms, 2),
            "error": self.error,
            "capabilities": list(self.capabilities),
        }


class ConnectorError(Exception):
    """Base error for the connector framework."""

    def __init__(self, message: str, connector: str = "", operation: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.connector = connector
        self.operation = operation


class ConnectorTimeoutError(ConnectorError):
    """Raised when a connector operation exceeds its configured timeout."""


class ConnectorUnavailableError(ConnectorError):
    """Raised when a connector is not configured or cannot be reached."""
@dataclass
class InternshipApplicant:
    '''Common model for internship applicants from various sources.

    Normalized fields so the recruitment pipeline can consume internship
    applicants without knowing the source format.
    '''
    applicant_id: str
    source: str
    candidate_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    college: Optional[str] = None
    course: Optional[str] = None
    duration: Optional[str] = None
    stipend: Optional[float] = None
    skills: List[str] = field(default_factory=list)
    status: str = 'pending'
    raw_data: Dict[str, Any] = field(default_factory=dict)
