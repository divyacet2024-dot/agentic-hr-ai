"""Source-agnostic ingestion of internship applicants from registered connectors."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from connectors.connector_manager import ConnectorManager
from connectors.models import InternshipApplicant
from connectors.normalization import normalize_generic
from services.internship_deduplication import InternshipApplicantDeduplicator
from services.internship_applicant_repository import InternshipApplicantRepository


@dataclass
class InternshipIngestionResult:
    """Structured outcome of a single source ingestion attempt."""

    source: str
    total_received: int = 0
    successfully_normalized: int = 0
    failed_records: List[Dict[str, Any]] = field(default_factory=list)
    duplicates: List[InternshipApplicant] = field(default_factory=list)
    applicants: List[InternshipApplicant] = field(default_factory=list)
    errors: List[Dict[str, Any]] = field(default_factory=list)


class InternshipIngestionService:
    """Consume structured applicant records through ``ConnectorManager`` only.

    This service has no source-specific ingestion branches.  Field mapping is
    delegated to ``normalize_generic`` and source-specific normalization stays
    within the connector normalization module.
    """

    def __init__(
        self,
        connector_manager: Optional[ConnectorManager] = None,
        deduplicator: Optional[InternshipApplicantDeduplicator] = None,
        persistence_repository: Optional[InternshipApplicantRepository] = None,
        persistence_enabled: bool = False,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.connector_manager = connector_manager or ConnectorManager()
        self.deduplicator = deduplicator or InternshipApplicantDeduplicator()
        self.persistence_repository = persistence_repository
        self.persistence_enabled = persistence_enabled
        self.logger = logger or logging.getLogger(__name__)
        self._collection: List[InternshipApplicant] = []

    def ingest(
        self,
        source: str,
        operation: str = "list_applicants",
        params: Optional[Dict[str, Any]] = None,
    ) -> InternshipIngestionResult:
        """Request records from a connector, normalize them, and deduplicate safely."""
        result = InternshipIngestionResult(source=source)
        try:
            response = self.connector_manager.execute(source, operation, params or {})
        except Exception as exc:  # pragma: no cover - defensive connector boundary
            self.logger.exception("Applicant ingestion failed for source %s: %s", source, exc)
            result.errors.append({"code": "connector_exception", "message": str(exc)})
            return result

        if not response.success:
            result.errors.append({
                "code": "connector_error",
                "message": response.error or "Connector request failed.",
                "configured": response.configured,
            })
            return result

        records, payload_error = self._extract_records(response.data)
        if payload_error:
            result.errors.append({"code": "invalid_payload", "message": payload_error})
            return result

        return self.ingest_records(source, records)

    def ingest_records(
        self,
        source: str,
        records: List[Any],
        *,
        persist: Optional[bool] = None,
        disable_email_deduplication: bool = False,
        require_candidate_name: bool = False,
    ) -> InternshipIngestionResult:
        """Normalize supplied records using the same source-agnostic pipeline."""
        result = InternshipIngestionResult(source=source)
        result.total_received = len(records)
        normalized: List[InternshipApplicant] = []
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                result.failed_records.append({
                    "index": index,
                    "record": record,
                    "error": "Applicant record must be an object.",
                })
                continue
            try:
                applicant = normalize_generic(record, source)
                if require_candidate_name and (
                    not isinstance(applicant.candidate_name, str) or not applicant.candidate_name.strip()
                ):
                    result.failed_records.append({
                        "index": index,
                        "error": "Applicant candidate name is required.",
                    })
                    continue
                normalized.append(applicant)
            except Exception as exc:  # Normalizers must not prevent other records from being ingested.
                self.logger.warning("Could not normalize applicant %s from %s: %s", index, source, exc)
                result.failed_records.append({"index": index, "error": "Applicant record could not be normalized."})

        result.successfully_normalized = len(normalized)
        deduplicated = self.deduplicator.deduplicate(
            normalized,
            self._collection,
            use_verified_email=not disable_email_deduplication,
        )
        accepted = deduplicated.accepted
        should_persist = self.persistence_enabled if persist is None else persist
        if should_persist:
            accepted = self._persist(accepted, result)
        self._collection.extend(accepted)
        result.applicants = accepted
        result.duplicates = deduplicated.duplicates
        return result

    def get_collection(self) -> List[InternshipApplicant]:
        """Return a copy of the service-scoped, unified applicant collection."""
        return list(self._collection)

    def _persist(
        self,
        applicants: List[InternshipApplicant],
        result: InternshipIngestionResult,
    ) -> List[InternshipApplicant]:
        """Persist accepted applicants only when a repository was explicitly supplied."""
        if self.persistence_repository is None:
            result.errors.append({
                "code": "persistence_not_configured",
                "message": "Persistence is enabled but no applicant repository is configured.",
            })
            return []

        try:
            self.persistence_repository.upsert_many(applicants)
            return applicants
        except Exception as exc:  # pragma: no cover - defensive storage boundary
            self.logger.exception("Applicant batch persistence failed for source %s", result.source)
            result.errors.append({"code": "persistence_error", "message": "Applicant persistence failed."})
            return []

    @staticmethod
    def _extract_records(payload: Any) -> Tuple[List[Any], Optional[str]]:
        """Extract a record sequence from generic connector response envelopes."""
        if payload is None:
            return [], None
        if isinstance(payload, list):
            return payload, None
        if not isinstance(payload, dict):
            return [], "Connector applicant payload must be a list or object."

        for key in ("applicants", "records", "items", "data"):
            if key in payload:
                return InternshipIngestionService._extract_records(payload[key])

        # A single object is a valid structured record from a generic connector.
        return [payload], None
