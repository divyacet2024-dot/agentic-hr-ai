"""Validated recruitment lifecycle transitions for shortlisted candidates."""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from connectors.audit_logger import ConnectorAuditLogger, connector_audit_logger
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_recruitment_repository import CandidateRecruitmentRepository, RecruitmentEntryInput
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository

_TRANSITIONS = {
    "shortlisted": {"waiting_list", "interview_pending", "rejected", "withdrawn"},
    "waiting_list": {"shortlisted", "rejected", "withdrawn"},
    "interview_pending": {"interview_scheduled", "rejected", "withdrawn"},
    "interview_scheduled": {"interviewed", "rejected", "withdrawn"},
    "interviewed": {"selected", "rejected", "withdrawn"},
    "selected": set(), "rejected": set(), "withdrawn": set(),
}


class CandidateRecruitmentService:
    def __init__(self, requirements: CandidateRequirementService, profiles: CandidateProfileRepository,
                 shortlists: CandidateShortlistRepository, repository: CandidateRecruitmentRepository,
                 audit: Optional[ConnectorAuditLogger] = None) -> None:
        self.requirements, self.profiles, self.shortlists, self.repository = requirements, profiles, shortlists, repository
        self.audit = audit or connector_audit_logger

    def add(self, requirement_id: str, candidate_profile_id: str, *, actor_id: str) -> Dict[str, object]:
        profile = self._validate_shortlisted(requirement_id, candidate_profile_id)
        record = self.repository.create(RecruitmentEntryInput(requirement_id, candidate_profile_id, actor_id))
        self._audit(actor_id, record, profile.source, None, "shortlisted", "candidate_added", "success")
        return self._safe(record, profile)

    def transition(self, recruitment_id: str, target: str, *, actor_id: str,
                   scheduled_at: Optional[datetime] = None, interview_notes: Optional[str] = None,
                   decision_note: Optional[str] = None) -> Dict[str, object]:
        record = self.repository.get(recruitment_id)
        if record is None: raise ValueError("recruitment_not_found")
        profile = self.profiles.get(record.candidate_profile_id)
        if profile is None: raise ValueError("candidate_profile_not_found")
        previous = record.status
        if target not in _TRANSITIONS.get(previous, set()):
            self._audit(actor_id, record, profile.source, previous, target, "invalid_transition", "invalid_transition")
            raise ValueError("invalid_transition")
        if target == "interview_scheduled" and scheduled_at is None:
            raise ValueError("scheduled_at_required")
        if scheduled_at is not None and target != "interview_scheduled":
            raise ValueError("scheduled_at_not_allowed")
        note = self._note(interview_notes, 2000) if interview_notes is not None else None
        decision = self._note(decision_note, 1000) if decision_note is not None else None
        updated = self.repository.update_status(recruitment_id, target, scheduled_at=scheduled_at,
                                                interview_notes=note, decision_note=decision)
        self._audit(actor_id, updated, profile.source, previous, target, self._action(target), "success")
        return self._safe(updated, profile)

    def get(self, recruitment_id: str) -> Dict[str, object]:
        record = self.repository.get(recruitment_id)
        if record is None: raise ValueError("recruitment_not_found")
        profile = self.profiles.get(record.candidate_profile_id)
        if profile is None: raise ValueError("candidate_profile_not_found")
        return self._safe(record, profile)

    def get_by_requirement(self, requirement_id: str, status: Optional[str] = None) -> List[Dict[str, object]]:
        if self.requirements.get(requirement_id) is None: raise ValueError("requirement_not_found")
        return [self._safe(record, profile) for record in self.repository.get_by_requirement(requirement_id, status)
                if (profile := self.profiles.get(record.candidate_profile_id)) is not None]

    def move_to_interview_pending(self, recruitment_id: str, *, actor_id: str) -> Dict[str, object]:
        return self.transition(recruitment_id, "interview_pending", actor_id=actor_id)

    def move_to_waiting_list(self, recruitment_id: str, *, actor_id: str, decision_note: Optional[str] = None) -> Dict[str, object]:
        return self.transition(recruitment_id, "waiting_list", actor_id=actor_id, decision_note=decision_note)

    def restore_from_waiting_list(self, recruitment_id: str, *, actor_id: str, decision_note: Optional[str] = None) -> Dict[str, object]:
        return self.transition(recruitment_id, "shortlisted", actor_id=actor_id, decision_note=decision_note)

    def schedule_interview(self, recruitment_id: str, scheduled_at: datetime, *, actor_id: str) -> Dict[str, object]:
        return self.transition(recruitment_id, "interview_scheduled", actor_id=actor_id, scheduled_at=scheduled_at)

    def complete_interview(self, recruitment_id: str, *, actor_id: str, interview_notes: Optional[str] = None) -> Dict[str, object]:
        return self.transition(recruitment_id, "interviewed", actor_id=actor_id, interview_notes=interview_notes)

    def select(self, recruitment_id: str, *, actor_id: str, decision_note: Optional[str] = None) -> Dict[str, object]:
        return self.transition(recruitment_id, "selected", actor_id=actor_id, decision_note=decision_note)

    def reject(self, recruitment_id: str, *, actor_id: str, decision_note: Optional[str] = None) -> Dict[str, object]:
        return self.transition(recruitment_id, "rejected", actor_id=actor_id, decision_note=decision_note)

    def withdraw(self, recruitment_id: str, *, actor_id: str) -> Dict[str, object]:
        return self.transition(recruitment_id, "withdrawn", actor_id=actor_id)

    def _validate_shortlisted(self, requirement_id: str, candidate_profile_id: str):
        if self.requirements.get(requirement_id) is None: raise ValueError("requirement_not_found")
        profile = self.profiles.get(candidate_profile_id)
        if profile is None: raise ValueError("candidate_profile_not_found")
        if self.shortlists.get_status(requirement_id, candidate_profile_id) != "shortlisted":
            raise ValueError("active_shortlist_required")
        return profile

    @staticmethod
    def _note(value: str, limit: int) -> Optional[str]:
        if not isinstance(value, str) or len(value) > limit: raise ValueError("invalid_note")
        return value.strip() or None

    @staticmethod
    def _action(target: str) -> str:
        return {"waiting_list": "candidate_waiting_list", "interview_pending": "interview_pending",
                "interview_scheduled": "interview_scheduled", "interviewed": "interview_completed",
                "selected": "candidate_selected", "rejected": "candidate_rejected",
                "withdrawn": "candidate_withdrawn"}[target]

    @staticmethod
    def _safe(record, profile) -> Dict[str, object]:
        return {"recruitment_id": record.recruitment_id, "requirement_id": record.requirement_id,
                "candidate_profile_id": record.candidate_profile_id, "status": record.status,
                "scheduled_at": record.scheduled_at, "interview_notes": record.interview_notes,
                "decision_note": record.decision_note, "created_by": record.created_by,
                "created_at": record.created_at, "updated_at": record.updated_at,
                "candidate": {"candidate_id": profile.profile_id, "name": profile.name,
                              "skills": list(profile.skills or []), "experience": list(profile.experience or []),
                              "location": profile.location, "source": profile.source}}

    def _audit(self, actor_id, record, source, previous, new, action, outcome) -> None:
        self.audit.log_candidate_recruitment(actor_id=actor_id, requirement_id=record.requirement_id,
            candidate_profile_id=record.candidate_profile_id, recruitment_id=record.recruitment_id,
            source=source, previous_status=previous, new_status=new, action=action, outcome=outcome)
