from __future__ import annotations

import hashlib
import imaplib
import json
import logging
import os
import re
from email import message_from_bytes
from email.header import decode_header
from email.utils import parseaddr
from abc import ABC, abstractmethod
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from database import get_session_factory
from models.candidate_application import CandidateApplication
from models.candidate_profile import CandidateProfile
from models.candidate_recruitment import CandidateRecruitment
from models.candidate_shortlist import CandidateShortlist
from models.hiring_requirement import HiringRequirement
from models.workflow import ApplicantSourceConnector, ApplicantSourceSyncAudit, IntakeApiKey, WorkflowActivity
from services.applicant_import_parser import (
    MAX_BYTES,
    ImportValidationError,
    apply_mapping,
    parse_applicant_import,
    validate_mapping,
)
from services.career_intake_service import CareerIntakeService
from services.internship.internship_integration_orchestrator import InternshipIntegrationOrchestrator

logger = logging.getLogger(__name__)

SOURCE_NAMES = {
    "careers_page": "Careers page",
    "linkedin": "LinkedIn",
    "naukri": "Naukri",
    "aicte_internship": "AICTE internship",
    "email": "Careers mailbox",
    "referral": "Referral",
    "bulk_upload": "Bulk upload",
    "other": "Other",
    "demo": "Demo data",
}
IMPORT_SOURCES = {"linkedin", "aicte_internship"}
CANONICAL_IMPORT_FIELDS = {
    "applicant_id", "source_reference", "candidate_name", "email", "phone",
    "college", "course", "duration", "stipend", "job_role", "requirement_id",
    "skills", "status",
}


class SourceConnector(ABC):
    source_id: str

    @abstractmethod
    def configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def sync(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    def acknowledge(self, record: dict[str, Any]) -> None:
        return None


class WebhookSourceConnector(SourceConnector):
    source_id = "careers_page"

    def __init__(self, session_factory: sessionmaker | None = None) -> None:
        self.session_factory = session_factory or get_session_factory()

    def configured(self) -> bool:
        try:
            with self.session_factory() as session:
                return bool(session.scalar(select(func.count()).select_from(IntakeApiKey).where(
                    IntakeApiKey.revoked_at.is_(None)
                )))
        except RuntimeError:
            return False

    def sync(self) -> list[dict[str, Any]]:
        return []


class FileImportSourceConnector(SourceConnector):
    def __init__(self, source_id: str) -> None:
        self.source_id = source_id

    def configured(self) -> bool:
        return False

    def sync(self) -> list[dict[str, Any]]:
        return []


class EmailSourceConnector(SourceConnector):
    source_id = "email"

    def configured(self) -> bool:
        return all(os.getenv(key, "").strip() for key in (
            "CAREERS_IMAP_HOST", "CAREERS_IMAP_USERNAME", "CAREERS_IMAP_PASSWORD",
        ))

    def sync(self) -> list[dict[str, Any]]:
        if not self.configured():
            return []
        host = os.getenv("CAREERS_IMAP_HOST", "").strip()
        username = os.getenv("CAREERS_IMAP_USERNAME", "").strip()
        password = os.getenv("CAREERS_IMAP_PASSWORD", "")
        folder = os.getenv("CAREERS_IMAP_FOLDER", "INBOX").strip() or "INBOX"
        port = int(os.getenv("CAREERS_IMAP_PORT", "993"))
        mailbox = imaplib.IMAP4_SSL(host, port)
        try:
            mailbox.login(username, password)
            mailbox.select(folder)
            status, data = mailbox.search(None, "UNSEEN")
            if status != "OK":
                raise RuntimeError("mailbox_search_failed")
            messages = []
            for message_id in (data[0] or b"").split()[-100:]:
                fetch_status, payload = mailbox.fetch(message_id, "(RFC822)")
                if fetch_status != "OK":
                    continue
                raw = next((item[1] for item in payload if isinstance(item, tuple)), None)
                if not raw:
                    continue
                message = message_from_bytes(raw)
                subject = _decode_header_value(message.get("Subject", ""))
                sender_name, sender_email = parseaddr(message.get("From", ""))
                role = _role_from_alert(subject, message)
                alert_source = _alert_source(subject, sender_email)
                if alert_source not in {"linkedin", "naukri"}:
                    continue
                body = ""
                for part in message.walk():
                    if part.get_content_type() == "text/plain":
                        body += (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
                if not _is_applicant_alert(alert_source, subject, body):
                    continue
                references: list[dict[str, Any]] = []
                message_id = message.get("Message-ID", "").strip()
                for part in message.walk():
                    if part.get_content_disposition() != "attachment":
                        continue
                    filename = part.get_filename() or ""
                    content = part.get_payload(decode=True) or b""
                    if filename.lower().endswith((".csv", ".xlsx")):
                        references.extend(dict(row, _imap_message_id=message_id) for row in _records_from_alert_attachment(filename, content))
                if not references:
                    candidate_email = _find_email(body)
                    candidate_name = _candidate_name_from_subject(subject)
                    if not candidate_email and not candidate_name:
                        continue
                    reference = _stable_mail_reference(message.get("Message-ID", ""), subject, sender_email)
                    messages.append({
                        "source": _alert_source(subject, sender_email),
                        "source_reference": reference,
                        "candidate_name": candidate_name or sender_name,
                        "email": candidate_email,
                        "job_role": role,
                        "_alert_subject": subject,
                        "_imap_message_id": message_id,
                    })
                else:
                    alert_source = _alert_source(subject, sender_email)
                    messages.extend(dict(item, source=alert_source, job_role=item.get("job_role") or role) for item in references)
                    for index, item in enumerate(messages[-len(references):]):
                        item["_imap_message_id"] = message_id
                        item["source_reference"] = item.get("source_reference") or item.get("applicant_id") or _stable_mail_reference(message_id, subject, f"{sender_email}|{index}")
                        item["candidate_name"] = item.get("candidate_name") or item.get("name") or "Applicant from alert"
                # Acknowledgement is deferred until record persistence succeeds.
            return messages
        finally:
            try:
                mailbox.logout()
            except Exception:
                pass

    def acknowledge(self, record: dict[str, Any]) -> None:
        message_id = str(record.get("_imap_message_id") or "").strip()
        if not message_id:
            return
        mailbox = imaplib.IMAP4_SSL(
            os.getenv("CAREERS_IMAP_HOST", "").strip(),
            int(os.getenv("CAREERS_IMAP_PORT", "993")),
        )
        try:
            mailbox.login(os.getenv("CAREERS_IMAP_USERNAME", "").strip(), os.getenv("CAREERS_IMAP_PASSWORD", ""))
            mailbox.select(os.getenv("CAREERS_IMAP_FOLDER", "INBOX").strip() or "INBOX")
            status, data = mailbox.search(None, "HEADER", "Message-ID", f'"{message_id}"')
            if status == "OK":
                for uid in (data[0] or b"").split():
                    mailbox.store(uid, "+FLAGS", "\\Seen")
        finally:
            try:
                mailbox.logout()
            except Exception:
                pass


class DemoSourceConnector(SourceConnector):
    source_id = "demo"

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled

    def configured(self) -> bool:
        return self.enabled

    def sync(self) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        return [
            {"_is_demo": True, "candidate_name": "Demo Applicant One", "email": "demo.applicant.one@example.test", "job_role": "AI Engineer", "source_reference": "demo-app-001"},
            {"_is_demo": True, "candidate_name": "Demo Applicant Two", "email": "demo.applicant.two@example.test", "job_role": "Software Engineer", "source_reference": "demo-app-002"},
        ]


class ApplicantTrackingService:
    """Persists normalized applicant records, connector state, sync audits, and reporting."""

    def __init__(self, session_factory: sessionmaker | None = None) -> None:
        self.session_factory = session_factory or get_session_factory()
        self.intake = CareerIntakeService(self.session_factory)
        self.connectors: dict[str, SourceConnector] = {
            "careers_page": WebhookSourceConnector(self.session_factory),
            "email": EmailSourceConnector(),
            "linkedin": FileImportSourceConnector("linkedin"),
            "naukri": FileImportSourceConnector("naukri"),
            "aicte_internship": FileImportSourceConnector("aicte_internship"),
            "referral": FileImportSourceConnector("referral"),
            "bulk_upload": FileImportSourceConnector("bulk_upload"),
            "other": FileImportSourceConnector("other"),
            "demo": DemoSourceConnector(os.getenv("ENABLE_DEMO_APPLICANTS", "false").casefold() == "true"),
        }
        self.orchestrator = InternshipIntegrationOrchestrator()
        self.source_catalog = {entry.source_id: entry for entry in self.orchestrator.list_sources()}

    def import_file(self, *, source: str, filename: str, content_type: str, content: bytes,
                    mapping: dict[str, str] | None, actor_id: str) -> dict[str, Any]:
        if source not in IMPORT_SOURCES:
            raise ImportValidationError("file_import_source_not_supported", "File import is available for LinkedIn and AICTE exports.")
        if not content or len(content) > MAX_BYTES:
            raise ImportValidationError("file_size_invalid", "The import file is empty or exceeds the upload limit.")
        parsed = parse_applicant_import(filename, content_type, content)
        mapping = validate_mapping(mapping)
        catalog_id = "aicte" if source == "aicte_internship" else source
        catalog_entry = self.source_catalog.get(catalog_id)
        if catalog_entry is None:
            raise ImportValidationError("unknown_import_source", "The source is not registered in the internship source catalog.")
        allowed_fields = CANONICAL_IMPORT_FIELDS
        if any(target not in allowed_fields for target in mapping.values()):
            raise ImportValidationError("invalid_mapping", "Column mapping contains unsupported fields.")
        counts = {"created": 0, "duplicates": 0, "failed": 0}
        for row in parsed.records:
            normalized = apply_mapping([row], mapping)[0]
            if normalized.get("candidate_name") is None and normalized.get("name") is not None:
                normalized["candidate_name"] = normalized["name"]
            if normalized.get("email") is None and normalized.get("applicant_email") is not None:
                normalized["email"] = normalized["applicant_email"]
            if normalized.get("job_role") is None and normalized.get("role") is not None:
                normalized["job_role"] = normalized["role"]
            normalized = {field_name: normalized[field_name] for field_name in allowed_fields if field_name in normalized}
            try:
                outcome = self.ingest_record(source=source, record=normalized, actor_id=actor_id)
                counts["duplicates" if outcome["duplicate"] else "created"] += 1
            except (ValueError, IntegrityError):
                counts["failed"] += 1
        self._record_import_audit(source, actor_id, len(parsed.records), counts)
        return {"source": source, "received": len(parsed.records), **counts, "sha256": parsed.digest}

    def ingest_record(self, *, source: str, record: dict[str, Any], actor_id: str | None = None) -> dict[str, Any]:
        is_demo = record.get("_is_demo") is True
        source_reference = record.get("source_reference") or record.get("application_id")
        if is_demo and source_reference:
            source_reference = f"demo:{source_reference}"
        return self.intake.record_imported_applicant(
            source=source,
            source_reference=source_reference,
            applicant_id=record.get("applicant_id"),
            applicant_name=record.get("candidate_name") or record.get("name"),
            applicant_email=record.get("email"),
            job_role=record.get("job_role") or record.get("role"),
            requirement_id=record.get("requirement_id"),
            status=str(record.get("status") or "applied"),
            created_by=actor_id,
            is_demo=is_demo,
            phone=record.get("phone"),
            profile_data={key: record[key] for key in ("college", "course", "duration", "stipend", "skills") if key in record},
        )

    def _record_import_audit(self, source: str, actor_id: str, received: int, counts: dict[str, int]) -> None:
        now = datetime.now(timezone.utc)
        with self.session_factory() as session:
            session.add(ApplicantSourceSyncAudit(
                source_id=source, actor_id=actor_id, started_at=now, completed_at=now,
                status="failed" if counts["failed"] else "success", attempts=1,
                received=received, created=counts["created"], duplicates=counts["duplicates"],
                failed=counts["failed"], error_code="record_ingestion_failed" if counts["failed"] else None,
                details={"operation": "file_import"},
            ))
            session.commit()

    def stats(self, *, role: str | None = None, source: str | None = None,
              from_date: date | None = None, to_date: date | None = None,
              include_demo: bool = False) -> dict[str, Any]:
        role_expr = func.coalesce(CandidateApplication.job_role, HiringRequirement.job_role)
        statement = select(CandidateApplication).outerjoin(
            HiringRequirement, CandidateApplication.requirement_id == HiringRequirement.requirement_id
        )
        is_demo_query = source == "demo"
        if is_demo_query:
            statement = statement.where(CandidateApplication.is_demo.is_(True))
        elif not include_demo:
            statement = statement.where(CandidateApplication.is_demo.is_(False))
        if role:
            statement = statement.where(func.lower(role_expr) == role.strip().casefold())
        if source and not is_demo_query:
            source = CareerIntakeService._normalize_source(source)
            statement = statement.where(CandidateApplication.source == source)
        if from_date:
            statement = statement.where(CandidateApplication.created_at >= datetime.combine(from_date, time.min, tzinfo=timezone.utc))
        if to_date:
            statement = statement.where(CandidateApplication.created_at < datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=timezone.utc))
        with self.session_factory() as session:
            applications = session.scalars(statement).all()
            per_role: dict[str, int] = {}
            per_source: dict[str, int] = {}
            per_day: dict[str, int] = {}
            for item in applications:
                role_name = item.job_role
                if not role_name and item.requirement_id:
                    requirement = session.get(HiringRequirement, item.requirement_id)
                    role_name = requirement.job_role if requirement else None
                role_name = role_name or "Unspecified"
                per_role[role_name] = per_role.get(role_name, 0) + 1
                source_key = "demo" if item.is_demo else item.source
                per_source[source_key] = per_source.get(source_key, 0) + 1
                created = item.created_at
                day = (created.date() if created.tzinfo else created.replace(tzinfo=timezone.utc).date()).isoformat()
                per_day[day] = per_day.get(day, 0) + 1
            profile_ids = {item.candidate_profile_id for item in applications if item.candidate_profile_id}
            shortlisted = sum(1 for item in applications if item.status == "shortlisted")
            hired = sum(1 for item in applications if item.status == "hired")
            if profile_ids:
                shortlist_profiles = set(session.scalars(select(CandidateShortlist.candidate_profile_id).where(
                    CandidateShortlist.candidate_profile_id.in_(profile_ids), CandidateShortlist.status == "shortlisted"
                )).all())
                hired_profiles = set(session.scalars(select(CandidateRecruitment.candidate_profile_id).where(
                    CandidateRecruitment.candidate_profile_id.in_(profile_ids), CandidateRecruitment.status == "selected"
                )).all())
                shortlisted = max(shortlisted, sum(1 for item in applications if item.candidate_profile_id in shortlist_profiles))
                hired = max(hired, sum(1 for item in applications if item.candidate_profile_id in hired_profiles))
            connector_statuses = self.connector_status()
            configured = [item["source"] for item in connector_statuses if item["configured"]]
            return {
                "total": len(applications),
                "has_data": bool(applications),
                "per_role": [{"role": key, "count": value} for key, value in sorted(per_role.items())],
                "per_source": [{"source": key, "label": SOURCE_NAMES.get(key, key), "count": value} for key, value in sorted(per_source.items())],
                "per_day": [{"date": key, "count": value} for key, value in sorted(per_day.items())],
                "shortlisted": shortlisted,
                "hired": hired,
                "configured_sources": configured,
                "no_data_sources": [item["source"] for item in connector_statuses if not item["configured"]],
            }

    def connector_status(self) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            saved = {row.source_id: row for row in session.scalars(select(ApplicantSourceConnector)).all()}
            audits = session.scalars(select(ApplicantSourceSyncAudit).order_by(ApplicantSourceSyncAudit.started_at.desc())).all()
            last_audit: dict[str, ApplicantSourceSyncAudit] = {}
            for row in audits:
                last_audit.setdefault(row.source_id, row)
            result = []
            for source_id, connector in self.connectors.items():
                config = saved.get(source_id)
                if source_id == "demo":
                    connector.enabled = bool(config.enabled) if config else connector.enabled
                configured = connector.configured()
                state = "manual_import" if source_id in IMPORT_SOURCES or source_id == "naukri" else "connected" if configured else "needs_setup"
                catalog_id = "aicte" if source_id == "aicte_internship" else source_id
                catalog_entry = self.source_catalog.get(catalog_id)
                audit = last_audit.get(source_id)
                result.append({
                    "source": source_id,
                    "label": SOURCE_NAMES[source_id],
                    "status": state,
                    "configured": configured,
                    "enabled": bool(config.enabled) if config else ((source_id == "email" or source_id == "demo") and configured),
                    "last_sync_at": audit.completed_at.isoformat() if audit and audit.completed_at else None,
                    "last_sync_status": audit.status if audit else None,
                    "last_error_code": audit.error_code if audit else None,
                    "setup_instructions": _setup_instructions(source_id),
                    "catalog_notes": catalog_entry.notes if catalog_entry else None,
                    "demo": source_id == "demo",
                })
            return result

    def set_connector_enabled(self, source_id: str, enabled: bool) -> dict[str, Any]:
        if source_id not in self.connectors:
            raise ValueError("unknown_source")
        with self.session_factory() as session:
            record = session.get(ApplicantSourceConnector, source_id)
            if record is None:
                record = ApplicantSourceConnector(source_id=source_id, enabled=enabled, config={})
            else:
                record.enabled = enabled
            session.add(record)
            session.commit()
        if source_id == "demo":
            self.connectors[source_id] = DemoSourceConnector(enabled)
        return next(row for row in self.connector_status() if row["source"] == source_id)

    def sync_enabled(self, *, actor_id: str | None = None, source_ids: list[str] | None = None) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            saved = {row.source_id: row for row in session.scalars(select(ApplicantSourceConnector)).all()}
        selected = source_ids if source_ids is not None else [
            key for key, connector in self.connectors.items()
            if (saved[key].enabled if key in saved else ((key == "email" and connector.configured()) or (key == "demo" and connector.configured())))
        ]
        if source_ids is not None:
            selected = [source for source in selected if source in self.connectors and (source not in saved or saved[source].enabled)]
        return [self._sync_one(self.connectors[source], actor_id) for source in selected if source in self.connectors]

    def _sync_one(self, connector: SourceConnector, actor_id: str | None) -> dict[str, Any]:
        source = connector.source_id
        now = datetime.now(timezone.utc)
        audit = ApplicantSourceSyncAudit(source_id=source, actor_id=actor_id, started_at=now, status="running")
        with self.session_factory() as session:
            session.add(audit)
            session.commit()
            sync_id = audit.sync_id
        received = created = duplicates = failed = 0
        attempts = 0
        error = None
        try:
            max_attempts = _sync_max_attempts()
        except RuntimeError as exc:
            max_attempts = 0
            error = str(exc)[:80]
        for attempts in range(1, max_attempts + 1):
            received = created = duplicates = failed = 0
            try:
                if source == "demo":
                    with self.session_factory() as session:
                        saved_config = session.get(ApplicantSourceConnector, source)
                        connector.enabled = bool(saved_config.enabled) if saved_config else connector.enabled
                if not connector.configured():
                    raise RuntimeError("connector_not_configured")
                rows = connector.sync()
                received = len(rows)
                mail_results: dict[str, bool] = {}
                mail_records: dict[str, dict[str, Any]] = {}
                for original in rows:
                    row = dict(original)
                    row_source = str(row.pop("source", "other" if row.get("_is_demo") else source))
                    is_demo = row.pop("_is_demo", False) is True
                    row.pop("_alert_subject", None)
                    message_id = str(row.get("_imap_message_id") or "")
                    try:
                        result = self.ingest_record(source=row_source, record={**row, "_is_demo": is_demo}, actor_id=actor_id)
                        if result["duplicate"]:
                            duplicates += 1
                        else:
                            created += 1
                        if message_id:
                            mail_results[message_id] = mail_results.get(message_id, True)
                            mail_records[message_id] = row
                    except (ValueError, IntegrityError):
                        failed += 1
                        if message_id:
                            mail_results[message_id] = False
                            mail_records[message_id] = row
                for message_id, succeeded in mail_results.items():
                    if succeeded:
                        try:
                            connector.acknowledge(mail_records[message_id])
                        except Exception as exc:
                            logger.warning("Applicant connector acknowledgement failed for %s.", source, exc_info=exc)
                            error = "connector_acknowledgement_failed"
                            break
                else:
                    error = "record_ingestion_failed" if failed else None
                if error and error != "connector_acknowledgement_failed" and attempts < max_attempts:
                    awaitable_sleep(_sync_retry_delay_seconds(attempts))
                    continue
                break
            except Exception as exc:
                error = str(exc)[:80] if isinstance(exc, RuntimeError) else "connector_sync_failed"
                if attempts < max_attempts:
                    awaitable_sleep(_sync_retry_delay_seconds(attempts))
        completed = datetime.now(timezone.utc)
        with self.session_factory() as session:
            record = session.get(ApplicantSourceSyncAudit, sync_id)
            record.completed_at = completed
            record.status = "success" if error is None else "failed"
            record.attempts = attempts
            record.received = received
            record.created = created
            record.duplicates = duplicates
            record.failed = failed
            record.error_code = error
            record.details = {"connector": connector.__class__.__name__}
            session.add(record)
            config = session.get(ApplicantSourceConnector, source)
            if config:
                config.last_sync_at = completed
                config.last_sync_status = record.status
                config.last_error_code = error
            session.commit()
        return {"source": source, "status": "success" if error is None else "failed", "received": received, "created": created, "duplicates": duplicates, "failed": failed, "attempts": attempts, "error_code": error, "completed_at": completed.isoformat()}


def awaitable_sleep(seconds: float) -> None:
    import time as time_module
    time_module.sleep(seconds)


def _decode_header_value(value: str) -> str:
    decoded = decode_header(value)
    return "".join(part.decode(encoding or "utf-8", errors="replace") if isinstance(part, bytes) else part for part, encoding in decoded)


def _is_applicant_alert(source: str, subject: str, body: str) -> bool:
    if source not in {"linkedin", "naukri"}:
        return False
    alert_text = f"{subject} {body}".casefold()
    return any(term in alert_text for term in (
        "application received", "new application", "new applicant", "applicant alert",
        "candidate applied", "has applied", "resume received", "applied to your job",
    ))


def _alert_source(subject: str, sender: str) -> str:
    text = f"{subject} {sender}".casefold()
    return "naukri" if "naukri" in text else "linkedin" if "linkedin" in text else "email"


def _role_from_alert(subject: str, message: Any) -> str | None:
    match = re.search(r"(?:for|role|job)\s*[:\-]?\s*([^\[\]|]+)", subject, re.I)
    return match.group(1).strip()[:255] if match else None


def _candidate_name_from_subject(subject: str) -> str | None:
    match = re.search(r"(?:application|applicant)\s*[:\-]\s*(.+)$", subject, re.I)
    return match.group(1).strip()[:255] if match else None


def _find_email(text: str) -> str | None:
    match = re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, re.I)
    return match.group(0) if match else None


def _stable_mail_reference(message_id: str, subject: str, sender: str) -> str:
    value = message_id.strip() or f"{subject}|{sender}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _records_from_alert_attachment(filename: str, content: bytes) -> list[dict[str, Any]]:
    parsed = parse_applicant_import(filename, "", content)
    return [dict(row, source_reference=row.get("source_reference") or row.get("applicant_id")) for row in parsed.records]


def _setup_instructions(source_id: str) -> str:
    if source_id == "careers_page":
        return "Create an intake API key in Settings and POST applicant data to /api/intake/webhook with X-API-Key."
    if source_id == "email":
        return "Configure CAREERS_IMAP_HOST, CAREERS_IMAP_USERNAME, CAREERS_IMAP_PASSWORD, and optionally CAREERS_IMAP_FOLDER."
    if source_id in IMPORT_SOURCES or source_id == "naukri":
        return "Import an authorized CSV/XLSX export and map its columns. No portal scraping is used."
    if source_id == "demo":
        return "Enable the Demo data connector to insert clearly labelled example applicants."
    return "Record the applicant source during intake; no external portal scraping is performed."


def _sync_max_attempts() -> int:
    try:
        return min(10, max(1, int(os.getenv("APPLICANT_SYNC_MAX_ATTEMPTS", "3"))))
    except ValueError as exc:
        raise RuntimeError("APPLICANT_SYNC_MAX_ATTEMPTS must be an integer.") from exc


def _sync_retry_delay_seconds(attempt: int) -> float:
    try:
        base = float(os.getenv("APPLICANT_SYNC_RETRY_DELAY_SECONDS", "0.25"))
    except ValueError as exc:
        raise RuntimeError("APPLICANT_SYNC_RETRY_DELAY_SECONDS must be numeric.") from exc
    return min(60.0, max(0.0, base) * (2 ** (attempt - 1)))


def default_sync_interval_seconds() -> int:
    try:
        minutes = int(os.getenv("APPLICANT_SYNC_INTERVAL_MINUTES", "15"))
    except ValueError as exc:
        raise RuntimeError("APPLICANT_SYNC_INTERVAL_MINUTES must be an integer.") from exc
    return max(1, minutes) * 60


__all__ = [
    "ApplicantTrackingService", "SourceConnector", "WebhookSourceConnector",
    "EmailSourceConnector", "FileImportSourceConnector", "DemoSourceConnector",
    "SOURCE_NAMES", "IMPORT_SOURCES", "default_sync_interval_seconds",
]

