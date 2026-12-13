"""Unified public, HR, and mailbox resume intake into the candidate pool."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import zipfile
import io
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agents.matching_agent import MatchingAgent
from database import get_session_factory
from models.candidate_application import CandidateApplication
from models.candidate_profile import CandidateProfile
from models.hiring_requirement import HiringRequirement
from models.workflow import WorkflowActivity
from models.candidate_recruitment import CandidateRecruitment
from models.candidate_shortlist import CandidateShortlist
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_search_service import CandidateSearchService
from services.parser_service import ParserService

logger = logging.getLogger(__name__)
MAX_RESUME_BYTES = 15 * 1024 * 1024
ALLOWED_RESUME_SUFFIXES = {".pdf", ".docx"}
GENERAL_POOL_SCOPE = "general"
APPLICATION_SOURCES = {
    "careers_page", "linkedin", "naukri", "aicte_internship",
    "email", "referral", "bulk_upload", "other",
}
LEGACY_SOURCE_ALIASES = {
    "career_site": "careers_page",
    "company_webhook": "careers_page",
    "hr_bulk_upload": "bulk_upload",
    "bulk_import": "bulk_upload",
    "aicte": "aicte_internship",
}
QUALIFYING_SCORE = 50.0
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CareerIntakeService:
    def __init__(
        self,
        session_factory=None,
        *,
        parser_service: ParserService | None = None,
        matching_agent: MatchingAgent | None = None,
        storage_dir: str | Path | None = None,
    ) -> None:
        self.session_factory = session_factory or get_session_factory()
        self.parser_service = parser_service or ParserService()
        self.matching_agent = matching_agent or MatchingAgent()
        self.storage_dir = Path(
            storage_dir or os.getenv(
                "CAREERS_RESUME_STORAGE_DIR",
                Path(__file__).resolve().parents[1] / "resumes" / "intake",
            )
        ).resolve()

    def enqueue(
        self,
        *,
        filename: str,
        content_type: str,
        content: bytes,
        source: str,
        source_reference: str | None = None,
        job_role: str | None = None,
        requirement_id: str | None = None,
        applicant_name: str | None = None,
        applicant_email: str | None = None,
        applicant_id: str | None = None,
        consent_for_ai: bool = False,
        public_application: bool = False,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        suffix = self._validate_resume(filename, content_type, content)
        source = self._normalize_source(source)
        reference = self._clean_optional(source_reference, 512)
        name = self._clean_optional(applicant_name, 255)
        email = self._normalize_email(applicant_email)
        verified_applicant_id = self._clean_optional(applicant_id, 255)
        if public_application and (not name or not email or not consent_for_ai):
            raise ValueError("applicant_details_and_ai_consent_required")

        digest = hashlib.sha256(content).hexdigest()
        scope = requirement_id or GENERAL_POOL_SCOPE
        with self.session_factory() as session:
            if requirement_id:
                requirement = session.get(HiringRequirement, requirement_id)
                if requirement is None or requirement.status != "active":
                    raise ValueError("job_not_found")
                if public_application and not requirement.is_public:
                    raise ValueError("job_not_open")
            duplicate = self._find_duplicate(
                session, scope, digest, source, verified_applicant_id, reference
            )
            if duplicate:
                return {
                    "application_id": duplicate.application_id,
                    "status": duplicate.status,
                    "duplicate": True,
                }

        self.storage_dir.mkdir(parents=True, exist_ok=True)
        stored_path = self.storage_dir / f"{uuid4().hex}{suffix}"
        try:
            stored_path.write_bytes(content)
        except OSError:
            logger.exception("Could not save an incoming resume.")
            raise ValueError("resume_storage_failed") from None

        application = CandidateApplication(
            requirement_id=requirement_id,
            application_scope=scope,
            applicant_name=name,
            applicant_email=email,
            normalized_email=email,
            applicant_id=verified_applicant_id,
            resume_sha256=digest,
            resume_path=str(stored_path),
            source=source,
            source_reference=reference,
            job_role=self._clean_optional(job_role, 255) or self._requirement_role(requirement_id),
            consent_for_ai=consent_for_ai,
            created_by=created_by,
            status="queued",
        )
        try:
            with self.session_factory() as session:
                session.add(application)
                session.flush()
                session.add(WorkflowActivity(
                    event_type="application.queued",
                    actor_id=created_by,
                    requirement_id=requirement_id,
                    application_id=application.application_id,
                    previous_status=None,
                    new_status="queued",
                    details={"source": source},
                ))
                session.commit()
                session.refresh(application)
                return {
                    "application_id": application.application_id,
                    "status": application.status,
                    "duplicate": False,
                }
        except IntegrityError:
            stored_path.unlink(missing_ok=True)
            with self.session_factory() as session:
                duplicate = self._find_duplicate(
                    session, scope, digest, source, verified_applicant_id, reference
                )
                if duplicate:
                    return {
                        "application_id": duplicate.application_id,
                        "status": duplicate.status,
                        "duplicate": True,
                    }
            raise ValueError("application_identity_conflict") from None
        except Exception:
            stored_path.unlink(missing_ok=True)
            logger.exception("Could not queue an incoming resume.")
            raise ValueError("application_queue_failed") from None

    def enqueue_zip(
        self,
        *,
        filename: str,
        content: bytes,
        source: str,
        requirement_id: str | None = None,
        created_by: str | None = None,
        max_files: int = 50,
        max_archive_bytes: int = 50 * 1024 * 1024,
        max_uncompressed_bytes: int = 250 * 1024 * 1024,
    ) -> dict[str, Any]:
        """Validate and queue a bounded ZIP of resume files without extracting to disk."""
        if PurePosixPath((filename or "").replace("\\", "/")).suffix.lower() != ".zip":
            raise ValueError("unsupported_archive_format")
        if not content or len(content) > max_archive_bytes:
            raise ValueError("archive_size_invalid")
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
        except (zipfile.BadZipFile, OSError) as exc:
            raise ValueError("invalid_archive_file") from exc

        queued: list[dict[str, Any]] = []
        validated_files: list[tuple[str, str, bytes]] = []
        seen_names: set[str] = set()
        try:
            entries = [item for item in archive.infolist() if not item.is_dir()]
            if not entries or len(entries) > max_files:
                raise ValueError("archive_file_count_invalid")
            total_uncompressed = 0
            for item in entries:
                normalized = item.filename.replace("\\", "/")
                path = PurePosixPath(normalized)
                if path.is_absolute() or ".." in path.parts or "\x00" in normalized:
                    raise ValueError("invalid_archive_path")
                suffix = path.suffix.lower()
                if item.flag_bits & 0x1:
                    raise ValueError("encrypted_archive_not_supported")
                if suffix not in ALLOWED_RESUME_SUFFIXES:
                    raise ValueError("unsupported_resume_format")
                total_uncompressed += item.file_size
                if total_uncompressed > max_uncompressed_bytes or item.file_size > MAX_RESUME_BYTES:
                    raise ValueError("archive_uncompressed_size_invalid")
                folded = normalized.casefold()
                if folded in seen_names:
                    raise ValueError("duplicate_archive_path")
                seen_names.add(folded)
                file_content = archive.read(item)
                self._validate_resume(
                    path.name,
                    "application/pdf" if suffix == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    file_content,
                )
                validated_files.append((path.name, suffix, file_content))
        except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
            raise ValueError("invalid_archive_file") from exc
        finally:
            archive.close()
        for name, suffix, file_content in validated_files:
            result = self.enqueue(
                filename=name,
                content_type=(
                    "application/pdf" if suffix == ".pdf"
                    else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                ),
                content=file_content,
                source=source,
                requirement_id=requirement_id,
                created_by=created_by,
            )
            queued.append({"original_name": name, **result})
        return {"files": queued, "total": len(queued)}

    def record_imported_applicant(
        self,
        *,
        source: str,
        source_reference: str | None = None,
        applicant_id: str | None = None,
        applicant_name: str | None = None,
        applicant_email: str | None = None,
        job_role: str | None = None,
        requirement_id: str | None = None,
        status: str = "applied",
        created_by: str | None = None,
        is_demo: bool = False,
        consent_for_ai: bool = False,
        phone: str | None = None,
        profile_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist a source record that does not include a resume file."""
        source = self._normalize_source(source)
        email = self._normalize_email(applicant_email)
        name = self._clean_optional(applicant_name, 255)
        reference = self._clean_optional(source_reference, 512)
        verified_applicant_id = self._clean_optional(applicant_id, 255)
        role = self._clean_optional(job_role, 255)
        if not email and not reference and not verified_applicant_id:
            raise ValueError("applicant_email_or_source_reference_required")
        if not name and not email:
            raise ValueError("applicant_identity_required")
        scope = requirement_id or GENERAL_POOL_SCOPE
        status_value = {
            "new": "applied", "submitted": "applied", "applied": "applied",
            "shortlisted": "shortlisted", "selected": "hired", "hired": "hired",
            "rejected": "rejected", "withdrawn": "withdrawn",
        }.get((status or "applied").strip().casefold(), "applied")
        with self.session_factory() as session:
            requirement = session.get(HiringRequirement, requirement_id) if requirement_id else None
            if requirement_id and requirement is None:
                raise ValueError("requirement_not_found")
            role = role or (requirement.job_role if requirement else None)
            existing = select(CandidateApplication).where(
                CandidateApplication.application_scope == scope,
                CandidateApplication.is_demo.is_(is_demo),
            )
            duplicate = None
            if reference:
                duplicate = session.scalar(existing.where(
                    CandidateApplication.source == source,
                    CandidateApplication.source_reference == reference,
                ))
            if duplicate is None and verified_applicant_id:
                duplicate = session.scalar(existing.where(
                    CandidateApplication.source == source,
                    CandidateApplication.applicant_id == verified_applicant_id,
                ))
            if duplicate is None and email:
                duplicate = session.scalar(existing.where(CandidateApplication.normalized_email == email))
            if duplicate:
                return {"application_id": duplicate.application_id, "duplicate": True, "status": duplicate.status}
            profile = None
            if not is_demo and verified_applicant_id:
                profile = session.scalar(select(CandidateProfile).where(
                    CandidateProfile.source == source,
                    CandidateProfile.applicant_id == verified_applicant_id,
                ))
            if profile is None and email and not is_demo:
                profile = session.scalar(select(CandidateProfile).where(CandidateProfile.normalized_email == email))
            if profile is None and not is_demo:
                profile = CandidateProfile(
                    source=source,
                    source_reference=reference[:255] if reference else None,
                    applicant_id=verified_applicant_id,
                    name=name,
                    email=email,
                    normalized_email=email,
                    phone=self._clean_optional(phone, 64),
                    skills=self._string_list((profile_data or {}).get("skills")),
                    raw_data=profile_data or {},
                )
                session.add(profile)
                session.flush()
            elif profile is not None:
                if phone and not profile.phone:
                    profile.phone = self._clean_optional(phone, 64)
                if profile_data:
                    profile.raw_data = {**(profile.raw_data or {}), **profile_data}
                    if profile_data.get("skills") and not profile.skills:
                        profile.skills = self._string_list(profile_data["skills"])
            application = CandidateApplication(
                requirement_id=requirement_id,
                application_scope=scope,
                candidate_profile_id=profile.profile_id if profile else None,
                applicant_name=name,
                applicant_email=email,
                normalized_email=email,
                applicant_id=verified_applicant_id,
                source=source,
                source_reference=reference,
                job_role=role,
                is_demo=is_demo,
                created_by=created_by,
                consent_for_ai=consent_for_ai,
                status=status_value,
            )
            session.add(application)
            try:
                session.flush()
                session.add(WorkflowActivity(
                    event_type="application.imported", actor_id=created_by,
                    requirement_id=requirement_id, application_id=application.application_id,
                    candidate_profile_id=application.candidate_profile_id,
                    new_status=status_value,
                    details={"source": source, "source_reference": reference, "job_role": role, "is_demo": is_demo},
                ))
                session.commit()
                return {"application_id": application.application_id, "duplicate": False, "status": status_value}
            except IntegrityError:
                session.rollback()
                duplicate_query = select(CandidateApplication).where(
                    CandidateApplication.application_scope == scope,
                    CandidateApplication.is_demo.is_(is_demo),
                )
                duplicate = None
                if reference:
                    duplicate = session.scalar(duplicate_query.where(
                        CandidateApplication.source == source,
                        CandidateApplication.source_reference == reference,
                    ))
                if duplicate is None and verified_applicant_id:
                    duplicate = session.scalar(duplicate_query.where(
                        CandidateApplication.source == source,
                        CandidateApplication.applicant_id == verified_applicant_id,
                    ))
                if duplicate is None and email:
                    duplicate = session.scalar(duplicate_query.where(CandidateApplication.normalized_email == email))
                if duplicate:
                    return {"application_id": duplicate.application_id, "duplicate": True, "status": duplicate.status}
                raise ValueError("application_identity_conflict") from None

    def process_application(self, application_id: str) -> None:
        with self.session_factory() as session:
            application = session.get(CandidateApplication, application_id)
            if application is None or application.status != "queued":
                return
            application.status = "processing"
            session.add(WorkflowActivity(
                event_type="application.status_changed", actor_id=application.created_by,
                requirement_id=application.requirement_id, application_id=application.application_id,
                candidate_profile_id=application.candidate_profile_id,
                previous_status="queued", new_status="processing", details={},
            ))
            session.commit()
            resume_path = Path(application.resume_path).resolve()
            expected_hash = application.resume_sha256
            source = application.source
            source_reference = application.source_reference
            job_role = application.job_role

        if resume_path is None or not resume_path.is_relative_to(self.storage_dir):
            self._set_failed(application_id, "resume_path_invalid")
            return
        try:
            digest = self._file_sha256(resume_path)
            if digest != expected_hash:
                self._set_failed(application_id, "resume_digest_mismatch")
                return
            parsed = self.parser_service._parse_resume_file(resume_path, source)
            if not isinstance(parsed, dict) or parsed.get("resume_extraction_status") != "parsed":
                self._set_failed(application_id, "resume_parse_failed")
                return
            self._complete_application(application_id, parsed)
        except Exception:
            logger.exception("Resume processing failed for application %s.", application_id)
            self._set_failed(application_id, "resume_processing_failed")

    def list_applications(self, requirement_id: str | None = None) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            statement = select(CandidateApplication).order_by(CandidateApplication.created_at.desc())
            if requirement_id:
                statement = statement.where(CandidateApplication.requirement_id == requirement_id)
            records = session.scalars(statement).all()
            return [self._application_view(record) for record in records]

    def screen_requirement(self, requirement_id: str) -> dict[str, Any]:
        requirements = CandidateRequirementService(self.session_factory)
        requirement = requirements.get(requirement_id)
        if requirement is None:
            raise ValueError("requirement_not_found")
        normalized = requirements.normalize_record(requirement)
        headcount = max(1, requirement.requested_count or 1)

        with self.session_factory() as session:
            applications = session.scalars(select(CandidateApplication).where(
                CandidateApplication.requirement_id == requirement_id,
                CandidateApplication.status == "screened",
                CandidateApplication.candidate_profile_id.is_not(None),
            )).all()
        applicant_ids = {item.candidate_profile_id for item in applications if item.candidate_profile_id}
        search = CandidateSearchService(CandidateProfileRepository(self.session_factory))
        applicant_results = search.search(normalized, candidate_profile_ids=applicant_ids)
        qualified_applicants = [
            item for item in applicant_results["ranked_candidates"]
            if (item.get("score") or 0) >= QUALIFYING_SCORE
        ][:headcount]

        wider_results: list[dict[str, Any]] = []
        if len(qualified_applicants) < headcount:
            wider_requirement = replace(normalized, requested_count=None)
            pool = search.search(wider_requirement)
            selected = {item["candidate_id"] for item in qualified_applicants}
            wider_results = [
                item for item in pool["ranked_candidates"]
                if item["candidate_id"] not in applicant_ids
                and item["candidate_id"] not in selected
                and (item.get("score") or 0) >= QUALIFYING_SCORE
            ][:headcount - len(qualified_applicants)]

        return {
            "requirement_id": requirement_id,
            "headcount": headcount,
            "qualified_job_applicants": len(qualified_applicants),
            "wider_pool_searched": len(qualified_applicants) < headcount,
            "ranked_candidates": [
                {**item, "screening_scope": "job_applicant"} for item in qualified_applicants
            ] + [
                {**item, "screening_scope": "wider_talent_pool"} for item in wider_results
            ],
        }

    def _complete_application(self, application_id: str, parsed: dict[str, Any]) -> None:
        with self.session_factory() as session:
            application = session.get(CandidateApplication, application_id)
            if application is None or application.status != "processing":
                return
            name = application.applicant_name or self._clean_optional(parsed.get("name"), 255)
            email = application.normalized_email or self._normalize_email(parsed.get("email"))
            scope_duplicate = self._find_duplicate(
                session,
                application.application_scope,
                application.resume_sha256,
                application.source,
                application.applicant_id,
                application.source_reference,
                exclude_application_id=application.application_id,
            )
            if scope_duplicate:
                application.status = "duplicate"
                application.candidate_profile_id = scope_duplicate.candidate_profile_id
                application.match_score = scope_duplicate.match_score
                application.match_details = dict(scope_duplicate.match_details or {})
                session.add(WorkflowActivity(
                    event_type="application.status_changed", actor_id=application.created_by,
                    requirement_id=application.requirement_id, application_id=application.application_id,
                    candidate_profile_id=application.candidate_profile_id,
                    previous_status="processing", new_status="duplicate", details={},
                ))
                session.commit()
                return

            candidate = self._find_candidate_identity(
                session,
                application.source,
                application.applicant_id,
                application.resume_sha256,
            )
            if candidate is None:
                candidate = CandidateProfile(
                    source=application.source,
                    source_reference=application.resume_sha256,
                    applicant_id=application.applicant_id,
                    resume_sha256=application.resume_sha256,
                    name=name,
                    email=email,
                    normalized_email=email,
                    phone=parsed.get("phone"),
                    skills=self._string_list(parsed.get("skills")),
                    education=self._string_list(parsed.get("education")),
                    projects=self._string_list(parsed.get("projects")),
                    experience=self._string_list(parsed.get("experience")),
                    cgpa=self._number_or_none(parsed.get("cgpa")),
                    location=parsed.get("location") if isinstance(parsed.get("location"), str) else None,
                    raw_data={
                        "resume_extraction_status": "parsed",
                        "source": application.source,
                    },
                    extraction_status="parsed",
                    profile_status="active",
                )
                try:
                    with session.begin_nested():
                        session.add(candidate)
                        session.flush()
                except IntegrityError:
                    candidate = self._find_candidate_identity(
                        session,
                        application.source,
                        application.applicant_id,
                        application.resume_sha256,
                    )
                    if candidate is None:
                        raise
                    self._merge_candidate_evidence(candidate, parsed, name, email)
            else:
                self._merge_candidate_evidence(candidate, parsed, name, email)
            application.candidate_profile_id = candidate.profile_id
            application.applicant_name = candidate.name
            application.applicant_email = candidate.email
            application.normalized_email = candidate.normalized_email

            requirement = session.get(HiringRequirement, application.requirement_id) if application.requirement_id else None
            if requirement:
                normalized_requirement = CandidateRequirementService(
                    self.session_factory
                ).normalize_record(requirement)
                matching_candidate = CandidateSearchService.profile_to_matching_input(
                    candidate, normalized_requirement
                )
                matched = self.matching_agent.match_candidate(
                    matching_candidate,
                    CandidateSearchService.matching_requirements_for_scoring(normalized_requirement),
                )
                application.match_score = float(matched.get("score", 0.0))
                application.match_details = {
                    "eligible": bool(matched.get("eligible")),
                    "matched_skills": list(matched.get("matched_skills") or []),
                    "missing_skills": list(matched.get("missing_skills") or []),
                    "explanation": str(matched.get("explanation") or ""),
                }
                application.status = "screened"
            else:
                application.status = "parsed"
            if requirement and application.match_score is not None and application.match_score >= QUALIFYING_SCORE:
                existing = session.scalar(select(CandidateRecruitment).where(
                    CandidateRecruitment.requirement_id == requirement.requirement_id,
                    CandidateRecruitment.candidate_profile_id == candidate.profile_id,
                ))
                shortlist = session.scalar(select(CandidateShortlist).where(
                    CandidateShortlist.requirement_id == requirement.requirement_id,
                    CandidateShortlist.candidate_profile_id == candidate.profile_id,
                ))
                active_count = session.scalar(select(func.count()).select_from(CandidateRecruitment).where(
                    CandidateRecruitment.requirement_id == requirement.requirement_id,
                    CandidateRecruitment.status.in_(["shortlisted", "interview_pending", "interview_scheduled", "interviewed", "selected"]),
                )) or 0
                proposed_status = "shortlisted" if active_count < max(1, requirement.requested_count or 1) else "waiting_list"
                previous_status = existing.status if existing else None
                if existing is None:
                    existing = CandidateRecruitment(
                        requirement_id=requirement.requirement_id,
                        candidate_profile_id=candidate.profile_id,
                        status=proposed_status,
                        created_by=application.created_by or "system",
                    )
                    session.add(existing)
                elif existing.status in {"waiting_list", "shortlisted"}:
                    existing.status = proposed_status
                previous_shortlist_status = shortlist.status if shortlist else None
                if proposed_status == "shortlisted":
                    if shortlist is None:
                        session.add(CandidateShortlist(
                            requirement_id=requirement.requirement_id,
                            candidate_profile_id=candidate.profile_id,
                            status="shortlisted",
                            created_by=application.created_by or "system",
                            decision_note="AI match score meets qualification threshold; human interview approval required.",
                        ))
                    elif shortlist.status != "shortlisted":
                        shortlist.status = "shortlisted"
                session.add(WorkflowActivity(
                    event_type="candidate.status_changed", actor_id=application.created_by,
                    requirement_id=requirement.requirement_id, application_id=application.application_id,
                    candidate_profile_id=candidate.profile_id,
                    previous_status=previous_status or previous_shortlist_status, new_status=proposed_status,
                    details={"match_score": application.match_score, "automated": True,
                             "decision": "recommendation_only", "human_rejection_required": True},
                ))
            elif requirement and application.match_score is not None:
                session.add(WorkflowActivity(
                    event_type="candidate.screened", actor_id=application.created_by,
                    requirement_id=requirement.requirement_id, application_id=application.application_id,
                    candidate_profile_id=candidate.profile_id,
                    previous_status="processing", new_status=application.status,
                    details={"match_score": application.match_score},
                ))
            else:
                session.add(WorkflowActivity(
                    event_type="application.status_changed", actor_id=application.created_by,
                    requirement_id=application.requirement_id, application_id=application.application_id,
                    candidate_profile_id=candidate.profile_id,
                    previous_status="processing", new_status=application.status, details={},
                ))
            session.commit()

    def _set_failed(self, application_id: str, code: str) -> None:
        with self.session_factory() as session:
            application = session.get(CandidateApplication, application_id)
            if application and application.status in {"queued", "processing"}:
                previous_status = application.status
                application.status = "failed"
                application.error_code = code
                session.add(WorkflowActivity(
                    event_type="application.status_changed", actor_id=application.created_by,
                    requirement_id=application.requirement_id, application_id=application.application_id,
                    candidate_profile_id=application.candidate_profile_id,
                    previous_status=previous_status, new_status="failed", details={"error_code": code},
                ))
                session.commit()

    @staticmethod
    def _find_duplicate(
        session: Session,
        scope: str,
        digest: str,
        source: str,
        applicant_id: str | None,
        source_reference: str | None = None,
        *,
        exclude_application_id: str | None = None,
    ) -> CandidateApplication | None:
        identity = [CandidateApplication.resume_sha256 == digest]
        if source_reference:
            identity.append(and_(
                CandidateApplication.source == source,
                CandidateApplication.source_reference == source_reference,
            ))
        if applicant_id:
            identity.append(and_(
                CandidateApplication.source == source,
                CandidateApplication.applicant_id == applicant_id,
            ))
        statement = select(CandidateApplication).where(
            CandidateApplication.application_scope == scope,
            or_(*identity),
        )
        if exclude_application_id:
            statement = statement.where(CandidateApplication.application_id != exclude_application_id)
        return session.scalar(statement.order_by(CandidateApplication.created_at))

    @staticmethod
    def _application_view(record: CandidateApplication) -> dict[str, Any]:
        return {
            "application_id": record.application_id,
            "requirement_id": record.requirement_id,
            "candidate_profile_id": record.candidate_profile_id,
            "applicant_name": record.applicant_name,
            "applicant_email": record.applicant_email,
            "source": record.source,
            "source_reference": record.source_reference,
            "consent_for_ai": record.consent_for_ai,
            "status": record.status,
            "match_score": record.match_score,
            "match_details": dict(record.match_details or {}),
            "error_code": record.error_code,
            "created_at": record.created_at,
        }

    @staticmethod
    def _validate_resume(filename: str, content_type: str, content: bytes) -> str:
        suffix = PurePosixPath((filename or "").replace("\\", "/")).suffix.lower()
        if suffix not in ALLOWED_RESUME_SUFFIXES:
            raise ValueError("unsupported_resume_format")
        if not content or len(content) > MAX_RESUME_BYTES:
            raise ValueError("resume_size_invalid")
        if suffix == ".pdf" and not content.startswith(b"%PDF-"):
            raise ValueError("invalid_resume_file")
        if suffix == ".docx":
            try:
                with zipfile.ZipFile(__import__("io").BytesIO(content)) as archive:
                    names = {item.filename.replace("\\", "/") for item in archive.infolist()}
                    uncompressed_size = sum(item.file_size for item in archive.infolist())
                    safe_names = all(
                        not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
                        for name in names
                    )
                    valid_docx = {"[Content_Types].xml", "word/document.xml"}.issubset(names)
                if not safe_names or not valid_docx or uncompressed_size > 30 * 1024 * 1024:
                    raise ValueError("invalid_resume_file")
            except (zipfile.BadZipFile, OSError) as exc:
                raise ValueError("invalid_resume_file") from exc
        mime = (content_type or "").split(";", 1)[0].strip().lower()
        allowed_mime = {
            ".pdf": {"", "application/pdf", "application/octet-stream"},
            ".docx": {
                "",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/octet-stream",
            },
        }
        if mime not in allowed_mime[suffix]:
            raise ValueError("resume_content_type_mismatch")
        return suffix

    def _requirement_role(self, requirement_id: str | None) -> str | None:
        if not requirement_id:
            return None
        with self.session_factory() as session:
            requirement = session.get(HiringRequirement, requirement_id)
            return self._clean_optional(requirement.job_role, 255) if requirement else None

    @staticmethod
    def _normalize_source(value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("invalid_application_source")
        source = value.strip().casefold()
        source = LEGACY_SOURCE_ALIASES.get(source, source)
        if source not in APPLICATION_SOURCES:
            raise ValueError("invalid_application_source")
        return source

    @staticmethod
    def _normalize_email(value: Any) -> str | None:
        if not isinstance(value, str) or not value.strip():
            return None
        email = value.strip().casefold()
        if len(email) > 320 or not EMAIL_RE.fullmatch(email):
            raise ValueError("invalid_email")
        return email

    @staticmethod
    def _clean_optional(value: Any, limit: int) -> str | None:
        if not isinstance(value, str):
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > limit:
            raise ValueError("applicant_field_too_long")
        return cleaned

    @staticmethod
    def _string_list(value: Any) -> list[str]:
        if isinstance(value, str):
            value = re.split(r"[,;|]", value)
        if not isinstance(value, list):
            return []
        return list(dict.fromkeys(item.strip() for item in value if isinstance(item, str) and item.strip()))

    @staticmethod
    def _number_or_none(value: Any) -> float | None:
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _merge_candidate_evidence(
        candidate: CandidateProfile,
        parsed: dict[str, Any],
        name: str | None,
        email: str | None,
    ) -> None:
        candidate.name = candidate.name or name
        candidate.email = candidate.email or email
        candidate.normalized_email = candidate.normalized_email or email
        candidate.phone = candidate.phone or parsed.get("phone")
        candidate.skills = list(dict.fromkeys([*(candidate.skills or []), *CareerIntakeService._string_list(parsed.get("skills"))]))
        candidate.education = list(dict.fromkeys([*(candidate.education or []), *CareerIntakeService._string_list(parsed.get("education"))]))
        candidate.projects = list(dict.fromkeys([*(candidate.projects or []), *CareerIntakeService._string_list(parsed.get("projects"))]))
        candidate.experience = list(dict.fromkeys([*(candidate.experience or []), *CareerIntakeService._string_list(parsed.get("experience"))]))
        candidate.cgpa = candidate.cgpa if candidate.cgpa is not None else CareerIntakeService._number_or_none(parsed.get("cgpa"))
        candidate.location = candidate.location or parsed.get("location")

    @staticmethod
    def _find_candidate_identity(
        session: Session,
        source: str,
        applicant_id: str | None,
        resume_sha256: str,
    ) -> CandidateProfile | None:
        if applicant_id:
            candidate = session.scalar(select(CandidateProfile).where(
                CandidateProfile.source == source,
                CandidateProfile.applicant_id == applicant_id,
            ))
            if candidate is not None:
                return candidate
        return session.scalar(select(CandidateProfile).where(
            CandidateProfile.resume_sha256 == resume_sha256
        ))

    @staticmethod
    def _file_sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
