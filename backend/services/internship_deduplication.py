"""Deterministic deduplication boundary for normalized internship applicants.

Only explicit stable identifiers are used.  Candidate names are deliberately
never used as a deduplication key.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Set

from connectors.models import InternshipApplicant


@dataclass
class DeduplicationResult:
    """Accepted applicants and records rejected as deterministic duplicates."""

    accepted: List[InternshipApplicant] = field(default_factory=list)
    duplicates: List[InternshipApplicant] = field(default_factory=list)


class InternshipApplicantDeduplicator:
    """Deduplicate using source/id first, then explicitly verified email only."""

    def deduplicate(
        self,
        applicants: Iterable[InternshipApplicant],
        existing: Iterable[InternshipApplicant] = (),
        use_verified_email: bool = True,
    ) -> DeduplicationResult:
        source_ids: Set[str] = set()
        verified_emails: Set[str] = set()
        for applicant in existing:
            source_ids.update(self._source_id_keys(applicant))
            if use_verified_email:
                verified_emails.update(self._verified_email_keys(applicant))

        result = DeduplicationResult()
        for applicant in applicants:
            source_keys = self._source_id_keys(applicant)
            email_keys = self._verified_email_keys(applicant) if use_verified_email else set()
            if source_keys & source_ids or email_keys & verified_emails:
                result.duplicates.append(applicant)
                continue

            result.accepted.append(applicant)
            source_ids.update(source_keys)
            verified_emails.update(email_keys)
        return result

    @staticmethod
    def _source_id_keys(applicant: InternshipApplicant) -> Set[str]:
        if not applicant.source or not applicant.applicant_id:
            return set()
        return {f"source-id:{applicant.source.strip().lower()}:{str(applicant.applicant_id).strip()}"}

    @staticmethod
    def _verified_email_keys(applicant: InternshipApplicant) -> Set[str]:
        if not applicant.email or not InternshipApplicantDeduplicator._email_is_verified(applicant):
            return set()
        return {f"verified-email:{applicant.email.strip().lower()}"}

    @staticmethod
    def _email_is_verified(applicant: InternshipApplicant) -> bool:
        raw = applicant.raw_data
        value = raw.get("email_verified", raw.get("is_email_verified", False))
        return value is True or (isinstance(value, str) and value.strip().lower() == "true")
