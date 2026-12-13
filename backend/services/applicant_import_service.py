"""Two-step, HR-controlled applicant import coordination without file storage."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from auth.config import auth_config
from connectors.audit_logger import ConnectorAuditLogger, connector_audit_logger
from connectors.models import InternshipApplicant
from services.applicant_import_parser import (
    ImportValidationError,
    ParsedApplicantImport,
    apply_mapping,
    parse_applicant_import,
    safe_display_value,
    validate_mapping,
)
from services.internship_applicant_repository import InternshipApplicantRepository
from services.internship_ingestion_service import InternshipIngestionService

_SOURCE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_PREVIEW_TTL_SECONDS = 15 * 60


class ImportConfirmationError(ValueError):
    """Safe confirmation failure carrying a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ApplicantImportPreview:
    preview_identifier: str
    sha256_digest: str
    source: str
    detected_format: str
    total_records: int
    accepted_records: int
    duplicate_records: int
    rejected_records: int
    validation_errors: List[Dict[str, str]]
    applicants: List[Dict[str, Any]]
    confirmation_required: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "preview_identifier": self.preview_identifier,
            "sha256_digest": self.sha256_digest,
            "source": self.source,
            "detected_format": self.detected_format,
            "total_records": self.total_records,
            "accepted_records": self.accepted_records,
            "duplicate_records": self.duplicate_records,
            "rejected_records": self.rejected_records,
            "validation_errors": self.validation_errors,
            "applicants": self.applicants,
            "confirmation_required": self.confirmation_required,
        }


class ApplicantImportService:
    """Preview and confirm authorized imports using the common ingestion path."""

    def __init__(
        self,
        repository: Optional[InternshipApplicantRepository] = None,
        audit_logger: Optional[ConnectorAuditLogger] = None,
    ) -> None:
        self.repository = repository
        self.audit_logger = audit_logger or connector_audit_logger

    def preview(
        self,
        *,
        actor_id: str,
        source: str,
        filename: str,
        content_type: str,
        content: bytes,
        mapping: Optional[Dict[str, str]] = None,
    ) -> ApplicantImportPreview:
        source = self._validate_source(source)
        digest = hashlib.sha256(content).hexdigest()
        try:
            parsed, mapped_records = self._parse_and_map(filename, content_type, content, mapping)
            result = self._ingest(source, mapped_records, persist=False)
            preview = ApplicantImportPreview(
                preview_identifier=self._create_preview_identifier(actor_id, source, parsed),
                sha256_digest=parsed.digest,
                source=source,
                detected_format=parsed.file_format,
                total_records=result.total_received,
                accepted_records=len(result.applicants),
                duplicate_records=len(result.duplicates),
                rejected_records=len(result.failed_records),
                validation_errors=self._result_errors(result),
                applicants=[self._safe_preview(applicant) for applicant in result.applicants],
            )
            self._audit(actor_id, source, parsed.file_format, digest, preview, "previewed")
            return preview
        except ImportValidationError as exc:
            self._audit_failure(actor_id, source, filename, digest, exc.code)
            raise

    def confirm(
        self,
        *,
        actor_id: str,
        source: str,
        filename: str,
        content_type: str,
        content: bytes,
        mapping: Optional[Dict[str, str]],
        preview_identifier: str,
        expected_digest: str,
    ) -> ApplicantImportPreview:
        source = self._validate_source(source)
        digest = hashlib.sha256(content).hexdigest()
        try:
            parsed, mapped_records = self._parse_and_map(filename, content_type, content, mapping)
        except ImportValidationError as exc:
            self._audit_failure(actor_id, source, filename, digest, exc.code)
            raise
        if not hmac.compare_digest(parsed.digest, expected_digest):
            self._audit_failure(actor_id, source, filename, parsed.digest, "digest_mismatch")
            raise ImportConfirmationError("digest_mismatch", "Uploaded file does not match the approved preview.")
        try:
            self._verify_preview_identifier(preview_identifier, actor_id, source, parsed)
        except ImportConfirmationError as exc:
            self._audit_failure(actor_id, source, filename, parsed.digest, exc.code)
            raise
        result = self._ingest(source, mapped_records, persist=True)
        if any(error.get("code") == "persistence_error" for error in result.errors):
            self._audit_failure(actor_id, source, filename, parsed.digest, "persistence_error")
            raise ImportConfirmationError("persistence_error", "Applicant import could not be persisted.")
        if any(error.get("code") == "persistence_not_configured" for error in result.errors):
            raise ImportConfirmationError("persistence_not_configured", "Applicant persistence is not configured.")
        preview = ApplicantImportPreview(
            preview_identifier=preview_identifier,
            sha256_digest=parsed.digest,
            source=source,
            detected_format=parsed.file_format,
            total_records=result.total_received,
            accepted_records=len(result.applicants),
            duplicate_records=len(result.duplicates),
            rejected_records=len(result.failed_records),
            validation_errors=self._result_errors(result),
            applicants=[self._safe_preview(applicant) for applicant in result.applicants],
            confirmation_required=False,
        )
        self._audit(actor_id, source, parsed.file_format, parsed.digest, preview, "persisted")
        return preview

    def _ingest(self, source: str, records: List[Dict[str, Any]], *, persist: bool):
        service = InternshipIngestionService(
            persistence_repository=self.repository,
            persistence_enabled=persist,
        )
        return service.ingest_records(
            source,
            records,
            persist=persist,
            disable_email_deduplication=True,
            require_candidate_name=True,
        )

    @staticmethod
    def _parse_and_map(filename: str, content_type: str, content: bytes, mapping: Optional[Dict[str, str]]):
        parsed = parse_applicant_import(filename, content_type, content)
        return parsed, apply_mapping(parsed.records, validate_mapping(mapping))

    @staticmethod
    def _validate_source(source: str) -> str:
        if not isinstance(source, str) or not _SOURCE_PATTERN.fullmatch(source):
            raise ImportValidationError("invalid_source", "Source must be a lowercase identifier.")
        return source

    @staticmethod
    def _result_errors(result) -> List[Dict[str, str]]:
        errors = [{"code": error.get("code", "record_error")} for error in result.errors]
        errors.extend({"code": "record_rejected"} for _ in result.failed_records)
        return errors

    @staticmethod
    def _safe_preview(applicant: InternshipApplicant) -> Dict[str, Any]:
        email = applicant.email
        if email and "@" in email:
            local, domain = email.split("@", 1)
            email = (local[:1] + "***@" + domain) if local else "***@" + domain
        elif email:
            email = "***"
        return {
            "applicant_id": safe_display_value(applicant.applicant_id),
            "candidate_name": safe_display_value(applicant.candidate_name),
            "email": email,
            "phone": "***" if applicant.phone else None,
            "college": safe_display_value(applicant.college),
            "course": safe_display_value(applicant.course),
            "duration": safe_display_value(applicant.duration),
            "stipend": applicant.stipend,
            "skills": safe_display_value(applicant.skills),
            "status": safe_display_value(applicant.status),
            "source": applicant.source,
        }

    def _create_preview_identifier(self, actor_id: str, source: str, parsed: ParsedApplicantImport) -> str:
        payload = {
            "actor_id": actor_id,
            "source": source,
            "digest": parsed.digest,
            "format": parsed.file_format,
            "expires_at": int(time.time()) + _PREVIEW_TTL_SECONDS,
            "nonce": uuid.uuid4().hex,
        }
        encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=")
        signature = hmac.new(auth_config.jwt_secret.encode(), encoded, hashlib.sha256).hexdigest()
        return encoded.decode() + "." + signature

    def _verify_preview_identifier(self, token: str, actor_id: str, source: str, parsed: ParsedApplicantImport) -> None:
        try:
            encoded_text, supplied_signature = token.rsplit(".", 1)
            encoded = encoded_text.encode()
            expected_signature = hmac.new(auth_config.jwt_secret.encode(), encoded, hashlib.sha256).hexdigest()
            payload = json.loads(base64.urlsafe_b64decode(encoded + b"=" * (-len(encoded) % 4)))
        except Exception as exc:
            raise ImportConfirmationError("invalid_preview", "Preview confirmation is invalid.") from exc
        if not hmac.compare_digest(expected_signature, supplied_signature):
            raise ImportConfirmationError("invalid_preview", "Preview confirmation is invalid.")
        if payload.get("expires_at", 0) < int(time.time()):
            raise ImportConfirmationError("preview_expired", "Preview confirmation has expired.")
        if (
            payload.get("actor_id") != actor_id
            or payload.get("source") != source
            or not hmac.compare_digest(payload.get("digest", ""), parsed.digest)
            or payload.get("format") != parsed.file_format
        ):
            raise ImportConfirmationError("preview_mismatch", "Preview does not match this import.")

    def _audit(self, actor_id: str, source: str, file_format: str, digest: str, preview: ApplicantImportPreview, outcome: str) -> None:
        self.audit_logger.log_import(
            actor_id=actor_id, source=source, file_format=file_format, digest=digest,
            accepted_count=preview.accepted_records, duplicate_count=preview.duplicate_records,
            rejected_count=preview.rejected_records, outcome=outcome,
        )

    def _audit_failure(self, actor_id: str, source: str, filename: str, digest: str, error_code: str) -> None:
        suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "unknown"
        self.audit_logger.log_import(
            actor_id=actor_id, source=source, file_format=suffix, digest=digest,
            accepted_count=0, duplicate_count=0, rejected_count=0, outcome="rejected", error_code=error_code,
        )
