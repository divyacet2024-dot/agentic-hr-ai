"""Orchestrate approved internship sources without source-specific workflows."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional

from connectors.audit_logger import ConnectorAuditLogger, connector_audit_logger
from connectors.config import ConnectorsConfig, connectors_config
from connectors.connector_manager import ConnectorManager
from connectors.connector_registry import ConnectorRegistry, connector_registry
from connectors.models import InternshipApplicant
from services.internship_applicant_repository import InternshipApplicantRepository
from services.internship_ingestion_service import InternshipIngestionService
from services.internship.internship_source_catalog import (
    InternshipSourceCatalogEntry,
    get_catalog_entry,
    list_catalog_entries,
)

_APPLICANT_CAPABILITY = "internship.applicants"


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class InternshipSourceDescriptor:
    """Safe metadata describing a registered source and its import fallback."""
    source_id: str
    display_name: str
    integration_type: str
    category: str = "other"
    connector_name: Optional[str] = None
    capabilities: List[str] = field(default_factory=list)
    configured: bool = False
    enabled: bool = True
    supports_applicant_ingestion: bool = False
    supports_webhook: bool = False
    supports_api: bool = False
    supports_file_import: bool = True
    supports_applicant_import: bool = True
    supports_job_import: bool = False
    supports_status_sync: bool = False
    documentation_url: Optional[str] = None
    requires_credentials: bool = False
    notes: str = ""
    integration_contract: Optional[Dict[str, object]] = None
    available: bool = False
    healthy: bool = False
    reason: Optional[str] = None
    status: str = "import_available"
    last_successful_sync: Optional[str] = None
    last_error_code: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy() | {"capabilities": list(self.capabilities)}


@dataclass
class InternshipSyncResult:
    """PII-free result for one generic connector synchronization attempt."""
    source: str
    attempted: bool = False
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    persisted: int = 0
    error_code: Optional[str] = None
    started_at: str = field(default_factory=_timestamp)
    completed_at: Optional[str] = None

    def complete(self) -> "InternshipSyncResult":
        self.completed_at = _timestamp()
        return self

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


class InternshipIntegrationOrchestrator:
    """Discover and synchronize capability-declared internship integrations.

    The secure import gateway remains the first-class fallback advertised for
    every registered source. This class neither handles files nor contains
    portal-specific logic, credentials, or external endpoints.
    """
    def __init__(self, *, registry: Optional[ConnectorRegistry] = None,
                 connector_manager: Optional[ConnectorManager] = None,
                 config: Optional[ConnectorsConfig] = None,
                 ingestion_service: Optional[InternshipIngestionService] = None,
                 persistence_repository: Optional[InternshipApplicantRepository] = None,
                 persistence_enabled: bool = False,
                 audit: Optional[ConnectorAuditLogger] = None,
                 logger: Optional[logging.Logger] = None) -> None:
        self.config = config or connectors_config
        self.registry = registry or connector_registry
        self.connector_manager = connector_manager or ConnectorManager(config=self.config, registry=self.registry)
        self.ingestion_service = ingestion_service or InternshipIngestionService(
            connector_manager=self.connector_manager, persistence_repository=persistence_repository,
            persistence_enabled=persistence_enabled,
        )
        self.persistence_enabled = persistence_enabled
        self.audit = audit or connector_audit_logger
        self.logger = logger or logging.getLogger(__name__)
        self._source_state: Dict[str, Dict[str, Optional[str]]] = {}

    def list_sources(self) -> List[InternshipSourceDescriptor]:
        """List catalog entries, including disabled metadata-only future sources."""
        return [self._descriptor(entry) for entry in list_catalog_entries()]

    def list_available_sources(self) -> List[InternshipSourceDescriptor]:
        return [item for item in self.list_sources() if item.available]

    def list_configured_sources(self) -> List[InternshipSourceDescriptor]:
        return [item for item in self.list_sources() if item.configured and item.enabled]

    def list_sources_by_capability(self, capability: str) -> List[InternshipSourceDescriptor]:
        """Return only configured and enabled executable sources for a capability."""
        return [item for item in self.list_configured_sources()
                if item.connector_name and capability in item.capabilities]

    def get_source(self, source: str) -> Optional[InternshipSourceDescriptor]:
        item = get_catalog_entry(source)
        return self._descriptor(item) if item is not None else None

    def get_source_status(self, source: str) -> Optional[Dict[str, Any]]:
        descriptor = self.get_source(source)
        return descriptor.to_dict() if descriptor is not None else None

    def health(self) -> List[Dict[str, Any]]:
        return [source.to_dict() for source in self.list_sources()]

    def sync_applicants(self, source: str, *, actor_id: str = "system") -> InternshipSyncResult:
        result = InternshipSyncResult(source=source)
        descriptor = self.get_source(source)
        if descriptor is None:
            return self._finish(result, actor_id, "unknown_source")
        if not descriptor.enabled:
            return self._finish(result, actor_id, "source_disabled")
        if not descriptor.supports_applicant_ingestion:
            return self._finish(result, actor_id, "unsupported_capability")
        if not descriptor.configured:
            return self._finish(result, actor_id, "official_integration_not_configured")
        result.attempted = True
        response = self.connector_manager.execute(source, "list_applicants")
        if not response.success:
            return self._finish(result, actor_id,
                "official_integration_not_configured" if not response.configured else "connector_error")
        records, payload_error = self.ingestion_service._extract_records(response.data)
        if payload_error:
            return self._finish(result, actor_id, "malformed_connector_response")
        ingestion = self.ingestion_service.ingest_records(
            source, records, persist=self.persistence_enabled,
            disable_email_deduplication=True,
        )
        result.accepted = len(ingestion.applicants)
        result.duplicates = len(ingestion.duplicates)
        result.rejected = len(ingestion.failed_records)
        result.persisted = result.accepted if self.persistence_enabled and not ingestion.errors else 0
        return self._finish(result, actor_id,
            str(ingestion.errors[0].get("code", "ingestion_error")) if ingestion.errors else None)

    def sync_all_configured_sources(self, *, actor_id: str = "system") -> List[InternshipSyncResult]:
        return [self.sync_applicants(item.source_id, actor_id=actor_id) for item in self.list_sources()
                if item.enabled and item.configured and item.supports_applicant_ingestion]

    def sync_sources(
        self,
        *,
        source_ids: Optional[List[str]] = None,
        capabilities: Optional[List[str]] = None,
        actor_id: str = "system",
    ) -> Dict[str, Any]:
        """Synchronize all eligible requested sources with per-source isolation."""
        requested = list(dict.fromkeys(source_ids or []))
        requested_capabilities = list(dict.fromkeys(capabilities or [_APPLICANT_CAPABILITY]))
        selected: Dict[str, InternshipSourceDescriptor] = {}
        if requested:
            for source in requested:
                descriptor = self.get_source(source)
                if descriptor is not None:
                    selected[source] = descriptor
        else:
            for capability in requested_capabilities:
                for descriptor in self.list_sources_by_capability(capability):
                    selected[descriptor.source_id] = descriptor

        eligible = [item.source_id for item in selected.values()
                    if item.enabled and item.configured and item.connector_name
                    and any(capability in item.capabilities for capability in requested_capabilities)]
        results: List[InternshipSyncResult] = []
        for source in eligible:
            try:
                results.append(self.sync_applicants(source, actor_id=actor_id))
            except Exception:  # pragma: no cover - defensive source isolation
                self.logger.exception("Internship source sync failed for %s", source)
                results.append(self._finish(InternshipSyncResult(source=source, attempted=True), actor_id, "connector_error"))
        successful = sum(1 for item in results if item.error_code is None)
        failed = len(results) - successful
        outcome = {
            "requested_sources": requested,
            "requested_capabilities": requested_capabilities,
            "eligible_sources": eligible,
            "results": [item.to_dict() for item in results],
            "total_candidates": sum(item.accepted for item in results),
            "successful_sources": successful,
            "failed_sources": failed,
        }
        self.audit.log_internship_sync_batch(
            actor_id=actor_id, requested_sources=requested,
            eligible_sources=eligible, successful_sources=successful,
            failed_sources=failed, candidate_count=outcome["total_candidates"],
            error_code="partial_failure" if failed else None,
        )
        return outcome

    def get_unified_applicants_for_matching(self) -> List[InternshipApplicant]:
        """Internal handoff boundary only; it never invokes matching/ranking."""
        repository = self.ingestion_service.persistence_repository
        if repository is None:
            return self.ingestion_service.get_collection()
        return [InternshipApplicant(
            applicant_id=record.applicant_id or "", source=record.source,
            candidate_name=record.candidate_name, email=record.email, phone=record.phone,
            college=record.college, course=record.course, duration=record.duration,
            stipend=record.stipend, skills=list(record.skills or []), status=record.status,
            raw_data=dict(record.raw_data or {}),
        ) for record in repository.list_all()]

    def _descriptor(self, catalog: InternshipSourceCatalogEntry) -> InternshipSourceDescriptor:
        source_id = catalog.source_id
        registered = self.registry.get_descriptor(catalog.connector_name) if catalog.connector_name else None
        capabilities = list(registered.get("capabilities", [])) if registered else list(catalog.capabilities)
        enabled = catalog.enabled_by_default and self.config.connector_enabled(source_id)
        configured = bool(catalog.connector_name and self.config.connector_configured(catalog.connector_name))
        applicants = _APPLICANT_CAPABILITY in capabilities
        state = self._source_state.get(source_id, {})
        if not enabled:
            status, integration_type, error = "disabled", "unavailable", "source_disabled"
        elif applicants and configured:
            status, integration_type, error = "ready", "official_api", state.get("last_error_code")
        elif applicants:
            status, integration_type, error = "import_available", "file_import", "official_integration_not_configured"
        else:
            status, integration_type, error = "import_available", "file_import", state.get("last_error_code")
        reason = None if status == "ready" else (
            "Source is disabled." if status == "disabled" else "Official integration not configured."
        )
        return InternshipSourceDescriptor(
            source_id=source_id, display_name=catalog.display_name, category=catalog.category,
            connector_name=catalog.connector_name,
            integration_type=integration_type, capabilities=capabilities, configured=configured,
            enabled=enabled, supports_applicant_ingestion=applicants, supports_webhook=False,
            supports_api=applicants and configured, supports_file_import=True,
            supports_applicant_import=True, supports_job_import="internship.jobs" in capabilities,
            supports_status_sync="internship.application_status" in capabilities,
            documentation_url=catalog.documentation_url, requires_credentials=catalog.requires_credentials,
            notes=catalog.notes,
            integration_contract=catalog.integration_contract.to_dict() if catalog.integration_contract else None,
            available=bool(catalog.connector_name), healthy=status == "ready",
            reason=reason, status=status, last_successful_sync=state.get("last_successful_sync"),
            last_error_code=error,
        )

    def _finish(self, result: InternshipSyncResult, actor_id: str,
                error_code: Optional[str]) -> InternshipSyncResult:
        result.error_code = error_code
        result.complete()
        state = self._source_state.setdefault(result.source, {})
        if error_code is None:
            state["last_successful_sync"] = result.completed_at
        state["last_error_code"] = error_code
        self.audit.log_internship_sync(
            actor_id=actor_id, source=result.source, operation="sync_applicants",
            success=error_code is None, accepted_count=result.accepted,
            duplicate_count=result.duplicates, rejected_count=result.rejected,
            persisted_count=result.persisted, error_code=error_code,
        )
        return result
