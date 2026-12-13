"""Persist reusable profiles from the existing resume-parser contract."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from models.candidate_profile import CandidateProfile
from services.candidate_profile_repository import CandidateProfileRepository
from services.parser_service import ParserService


@dataclass
class CandidateProfileIngestionResult:
    source: str
    total_received: int = 0
    accepted: int = 0
    duplicates: int = 0
    persisted: int = 0
    failed_records: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[Dict[str, str]] = field(default_factory=list)


class CandidateProfileIngestionService:
    """Persist profiles, deduplicating only verified identity keys."""
    def __init__(self, repository: CandidateProfileRepository,
                 parser_service: Optional[ParserService] = None,
                 logger: Optional[logging.Logger] = None) -> None:
        self.repository = repository
        self.parser_service = parser_service or ParserService()
        self.logger = logger or logging.getLogger(__name__)

    @staticmethod
    def resume_sha256(path: str | Path) -> str:
        digest = hashlib.sha256()
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def ingest_folder(self, folder_path: str | Path, *, source: str = "uploaded_file") -> CandidateProfileIngestionResult:
        """Parse each existing resume once and atomically persist valid profiles.

        ParserService's existing file iteration and single-file parser are used
        to keep a deterministic digest associated with each parsed result.
        """
        result = CandidateProfileIngestionResult(source=source)
        try:
            paths = self.parser_service._iter_resume_files(Path(folder_path))
        except (FileNotFoundError, NotADirectoryError, OSError):
            result.errors.append({"code": "resume_folder_invalid"})
            return result
        records: List[Tuple[str, Dict[str, Any]]] = []
        seen_digests = set()
        for index, path in enumerate(paths):
            result.total_received += 1
            try:
                digest = self.resume_sha256(path)
                # Avoid reparsing a resume already represented by persistent
                # evidence, while preserving a duplicate count for HR reports.
                if digest in seen_digests or self.repository.find_by_resume_sha256(digest) is not None:
                    result.duplicates += 1
                    continue
                seen_digests.add(digest)
                records.append((digest, self.parser_service._parse_resume_file(path, source)))
            except (OSError, ValueError, RuntimeError):
                result.failed_records.append({"index": index, "code": "resume_parse_failed"})
        return self.ingest_parsed_records(records, source=source, result=result)

    def ingest_parsed_records(
        self,
        records: Sequence[Tuple[str, Dict[str, Any]]],
        *,
        source: str = "uploaded_file",
        result: Optional[CandidateProfileIngestionResult] = None,
    ) -> CandidateProfileIngestionResult:
        """Persist controlled parser output with its precomputed resume digest."""
        result = result or CandidateProfileIngestionResult(source=source, total_received=len(records))
        accepted: List[CandidateProfile] = []
        seen_digests = set()
        seen_applicant_ids = set()
        for index, item in enumerate(records):
            try:
                digest, parsed = item
                if not isinstance(digest, str) or len(digest) != 64 or not isinstance(parsed, dict):
                    raise ValueError("invalid_parser_record")
                profile = self._profile_from_parser_output(parsed, source=source, digest=digest)
                applicant_id = profile.applicant_id
                source_applicant = (source, applicant_id) if applicant_id else None
                if (
                    digest in seen_digests
                    or self.repository.find_by_resume_sha256(digest) is not None
                    or (source_applicant and (
                        source_applicant in seen_applicant_ids
                        or self.repository.find_by_source_applicant_id(source, applicant_id) is not None
                    ))
                ):
                    result.duplicates += 1
                    continue
                seen_digests.add(digest)
                if source_applicant:
                    seen_applicant_ids.add(source_applicant)
                accepted.append(profile)
            except (TypeError, ValueError):
                result.failed_records.append({"index": index, "code": "invalid_parser_record"})
        result.accepted = len(accepted)
        if not accepted:
            return result
        try:
            self.repository.upsert_many(accepted)
            result.persisted = len(accepted)
        except Exception:
            # No record data, file names, or PII are logged at this boundary.
            self.logger.error("Candidate profile batch persistence failed")
            result.errors.append({"code": "persistence_error"})
        return result

    @staticmethod
    def _profile_from_parser_output(parsed: Dict[str, Any], *, source: str, digest: str) -> CandidateProfile:
        if parsed.get("resume_extraction_status") != "parsed" or not isinstance(parsed.get("name"), str) or not parsed["name"].strip():
            raise ValueError("parser_output_not_persistable")
        return CandidateProfile(
            source=source,
            source_reference=digest,
            applicant_id=(
                parsed.get("applicant_id").strip()[:255]
                if isinstance(parsed.get("applicant_id"), str) and parsed.get("applicant_id").strip()
                else None
            ),
            resume_sha256=digest,
            name=parsed.get("name"),
            email=parsed.get("email") if isinstance(parsed.get("email"), str) else None,
            phone=parsed.get("phone") if isinstance(parsed.get("phone"), str) else None,
            skills=CandidateProfileIngestionService._string_list(parsed.get("skills")),
            education=CandidateProfileIngestionService._string_list(parsed.get("education")),
            projects=CandidateProfileIngestionService._string_list(parsed.get("projects")),
            experience=CandidateProfileIngestionService._string_list(parsed.get("experience")),
            cgpa=CandidateProfileIngestionService._number_or_none(parsed.get("cgpa")),
            location=parsed.get("location") if isinstance(parsed.get("location"), str) else None,
            raw_data=dict(parsed),
            extraction_status=str(parsed.get("resume_extraction_status")),
            profile_status="active",
        )

    @staticmethod
    def _string_list(value: Any) -> List[str]:
        return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []

    @staticmethod
    def _number_or_none(value: Any) -> Optional[float]:
        if isinstance(value, bool) or value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
