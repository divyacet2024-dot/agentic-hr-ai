"""Atomic SQLAlchemy persistence for requirement-scoped recruitment records."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.candidate_recruitment import CandidateRecruitment


@dataclass(frozen=True)
class RecruitmentEntryInput:
    requirement_id: str
    candidate_profile_id: str
    created_by: str


class CandidateRecruitmentRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def create(self, entry: RecruitmentEntryInput) -> CandidateRecruitment:
        with self.session_factory() as session:
            try:
                record = self._create_in_session(session, entry)
                session.commit(); session.refresh(record)
                return record
            except Exception:
                session.rollback(); raise

    def create_many(self, entries: Iterable[RecruitmentEntryInput]) -> List[CandidateRecruitment]:
        with self.session_factory() as session:
            records: List[CandidateRecruitment] = []
            try:
                for entry in entries:
                    records.append(self._create_in_session(session, entry))
                session.commit()
                for record in records: session.refresh(record)
                return records
            except Exception:
                session.rollback(); raise

    def get(self, recruitment_id: str) -> Optional[CandidateRecruitment]:
        with self.session_factory() as session:
            return session.get(CandidateRecruitment, recruitment_id)

    def get_for_candidate(self, requirement_id: str, candidate_profile_id: str) -> Optional[CandidateRecruitment]:
        with self.session_factory() as session:
            return session.scalar(select(CandidateRecruitment).where(
                CandidateRecruitment.requirement_id == requirement_id,
                CandidateRecruitment.candidate_profile_id == candidate_profile_id,
            ))

    def get_by_requirement(self, requirement_id: str, status: Optional[str] = None) -> List[CandidateRecruitment]:
        with self.session_factory() as session:
            statement = select(CandidateRecruitment).where(CandidateRecruitment.requirement_id == requirement_id)
            if status is not None: statement = statement.where(CandidateRecruitment.status == status)
            return list(session.scalars(statement.order_by(CandidateRecruitment.created_at)))

    def status_by_profile_ids(self, requirement_id: str, profile_ids: Iterable[str]) -> dict[str, str]:
        ids = list(profile_ids)
        if not ids: return {}
        with self.session_factory() as session:
            records = session.scalars(select(CandidateRecruitment).where(
                CandidateRecruitment.requirement_id == requirement_id,
                CandidateRecruitment.candidate_profile_id.in_(ids),
            ))
            return {record.candidate_profile_id: record.status for record in records}

    def update_status(self, recruitment_id: str, new_status: str, *, scheduled_at: Optional[datetime] = None,
                      interview_notes: Optional[str] = None, decision_note: Optional[str] = None) -> Optional[CandidateRecruitment]:
        with self.session_factory() as session:
            try:
                record = session.get(CandidateRecruitment, recruitment_id)
                if record is None: return None
                record.status = new_status
                if scheduled_at is not None: record.scheduled_at = scheduled_at
                if interview_notes is not None: record.interview_notes = interview_notes
                if decision_note is not None: record.decision_note = decision_note
                session.commit(); session.refresh(record)
                return record
            except Exception:
                session.rollback(); raise

    # These focused operations keep the repository contract clear; lifecycle
    # validation remains in CandidateRecruitmentService.
    def schedule_interview(self, recruitment_id: str, scheduled_at: datetime) -> Optional[CandidateRecruitment]:
        return self.update_status(recruitment_id, "interview_scheduled", scheduled_at=scheduled_at)

    def mark_interview_completed(self, recruitment_id: str, interview_notes: Optional[str] = None) -> Optional[CandidateRecruitment]:
        return self.update_status(recruitment_id, "interviewed", interview_notes=interview_notes)

    def select_candidate(self, recruitment_id: str, decision_note: Optional[str] = None) -> Optional[CandidateRecruitment]:
        return self.update_status(recruitment_id, "selected", decision_note=decision_note)

    def reject_candidate(self, recruitment_id: str, decision_note: Optional[str] = None) -> Optional[CandidateRecruitment]:
        return self.update_status(recruitment_id, "rejected", decision_note=decision_note)

    def withdraw_candidate(self, recruitment_id: str) -> Optional[CandidateRecruitment]:
        return self.update_status(recruitment_id, "withdrawn")

    def update_status_many(self, updates: Iterable[tuple[str, str]]) -> List[CandidateRecruitment]:
        """Atomically update records; callers enforce transition validity first."""
        with self.session_factory() as session:
            records: List[CandidateRecruitment] = []
            try:
                for recruitment_id, status in updates:
                    record = session.get(CandidateRecruitment, recruitment_id)
                    if record is None: raise ValueError("recruitment_not_found")
                    record.status = status; records.append(record)
                session.commit()
                for record in records: session.refresh(record)
                return records
            except Exception:
                session.rollback(); raise

    @staticmethod
    def _create_in_session(session: Session, entry: RecruitmentEntryInput) -> CandidateRecruitment:
        record = session.scalar(select(CandidateRecruitment).where(
            CandidateRecruitment.requirement_id == entry.requirement_id,
            CandidateRecruitment.candidate_profile_id == entry.candidate_profile_id,
        ))
        if record is None:
            record = CandidateRecruitment(requirement_id=entry.requirement_id,
                candidate_profile_id=entry.candidate_profile_id, created_by=entry.created_by, status="shortlisted")
            session.add(record); session.flush()
        return record
