"""Validation and safe HR-facing views for persistent candidate shortlists."""
from __future__ import annotations

from typing import Dict, List, Optional

from connectors.audit_logger import ConnectorAuditLogger, connector_audit_logger
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository, ShortlistEntryInput


class CandidateShortlistService:
    def __init__(self, requirements: CandidateRequirementService,
                 profiles: CandidateProfileRepository, repository: CandidateShortlistRepository,
                 audit: Optional[ConnectorAuditLogger] = None) -> None:
        self.requirements = requirements
        self.profiles = profiles
        self.repository = repository
        self.audit = audit or connector_audit_logger

    def add(self, requirement_id: str, candidate_profile_id: str, *, created_by: str,
            decision_note: Optional[str] = None):
        requirement, profile = self._validated_entities(requirement_id, candidate_profile_id)
        note = self._note(decision_note)
        entry = self.repository.add(ShortlistEntryInput(requirement_id, candidate_profile_id, created_by, note))
        self._audit(created_by, requirement_id, candidate_profile_id, profile.source, "shortlisted", "success")
        return self._safe_entry(entry, profile)

    def remove(self, requirement_id: str, candidate_profile_id: str, *, actor_id: str):
        requirement, profile = self._validated_entities(requirement_id, candidate_profile_id)
        entry = self.repository.remove(requirement_id, candidate_profile_id)
        if entry is None:
            self._audit(actor_id, requirement_id, candidate_profile_id, profile.source, "removed", "not_shortlisted")
            raise ValueError("candidate is not shortlisted for this requirement")
        self._audit(actor_id, requirement_id, candidate_profile_id, profile.source, "removed", "success")
        return self._safe_entry(entry, profile)

    def get_by_requirement(self, requirement_id: str) -> List[Dict[str, object]]:
        if self.requirements.get(requirement_id) is None:
            raise ValueError("requirement not found")
        result = []
        for entry in self.repository.get_by_requirement(requirement_id):
            profile = self.profiles.get(entry.candidate_profile_id)
            if profile is not None:
                result.append(self._safe_entry(entry, profile))
        return result

    def _validated_entities(self, requirement_id: str, candidate_profile_id: str):
        requirement = self.requirements.get(requirement_id)
        if requirement is None:
            raise ValueError("requirement not found")
        profile = self.profiles.get(candidate_profile_id)
        if profile is None:
            raise ValueError("candidate profile not found")
        return requirement, profile

    @staticmethod
    def _note(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str) or len(value) > 1000:
            raise ValueError("decision note is invalid")
        return value.strip() or None

    @staticmethod
    def _safe_entry(entry, profile) -> Dict[str, object]:
        return {
            "shortlist_id": entry.shortlist_id, "requirement_id": entry.requirement_id,
            "candidate_profile_id": entry.candidate_profile_id, "status": entry.status,
            "decision_note": entry.decision_note, "created_by": entry.created_by,
            "created_at": entry.created_at, "updated_at": entry.updated_at,
            "candidate": {
                "candidate_id": profile.profile_id, "name": profile.name,
                "skills": list(profile.skills or []), "experience": list(profile.experience or []),
                "education": list(profile.education or []), "location": profile.location,
                "source": profile.source,
            },
        }

    def _audit(self, actor_id: str, requirement_id: str, candidate_profile_id: str,
               source: str, action: str, outcome: str) -> None:
        self.audit.log_candidate_shortlist(
            actor_id=actor_id, requirement_id=requirement_id,
            candidate_profile_id=candidate_profile_id, source=source,
            action=action, outcome=outcome,
        )
