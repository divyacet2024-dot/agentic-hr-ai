"""Atomic persistence operations for requirement-specific candidate shortlists."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.candidate_shortlist import CandidateShortlist


@dataclass(frozen=True)
class ShortlistEntryInput:
    requirement_id: str
    candidate_profile_id: str
    created_by: str
    decision_note: Optional[str] = None


class CandidateShortlistRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def add(self, entry: ShortlistEntryInput) -> CandidateShortlist:
        with self.session_factory() as session:
            try:
                record = self._add_in_session(session, entry)
                session.commit()
                session.refresh(record)
                return record
            except Exception:
                session.rollback()
                raise

    def add_many(self, entries: Iterable[ShortlistEntryInput]) -> List[CandidateShortlist]:
        """Atomically add/reactivate an entire validated shortlist batch."""
        with self.session_factory() as session:
            records: List[CandidateShortlist] = []
            try:
                for entry in entries:
                    records.append(self._add_in_session(session, entry))
                session.commit()
                for record in records:
                    session.refresh(record)
                return records
            except Exception:
                session.rollback()
                raise

    def get_by_requirement(self, requirement_id: str, *, include_removed: bool = False) -> List[CandidateShortlist]:
        with self.session_factory() as session:
            statement = select(CandidateShortlist).where(CandidateShortlist.requirement_id == requirement_id)
            if not include_removed:
                statement = statement.where(CandidateShortlist.status == "shortlisted")
            return list(session.scalars(statement.order_by(CandidateShortlist.created_at)))

    def get_status(self, requirement_id: str, candidate_profile_id: str) -> Optional[str]:
        with self.session_factory() as session:
            record = session.scalar(select(CandidateShortlist).where(
                CandidateShortlist.requirement_id == requirement_id,
                CandidateShortlist.candidate_profile_id == candidate_profile_id,
            ))
            return record.status if record is not None else None

    def shortlisted_profile_ids(self, requirement_id: str) -> set[str]:
        return {entry.candidate_profile_id for entry in self.get_by_requirement(requirement_id)}

    def remove(self, requirement_id: str, candidate_profile_id: str) -> Optional[CandidateShortlist]:
        with self.session_factory() as session:
            try:
                record = session.scalar(select(CandidateShortlist).where(
                    CandidateShortlist.requirement_id == requirement_id,
                    CandidateShortlist.candidate_profile_id == candidate_profile_id,
                ))
                if record is None:
                    return None
                record.status = "removed"
                session.commit()
                session.refresh(record)
                return record
            except Exception:
                session.rollback()
                raise

    @staticmethod
    def _add_in_session(session: Session, entry: ShortlistEntryInput) -> CandidateShortlist:
        record = session.scalar(select(CandidateShortlist).where(
            CandidateShortlist.requirement_id == entry.requirement_id,
            CandidateShortlist.candidate_profile_id == entry.candidate_profile_id,
        ))
        if record is None:
            record = CandidateShortlist(
                requirement_id=entry.requirement_id, candidate_profile_id=entry.candidate_profile_id,
                created_by=entry.created_by, decision_note=entry.decision_note, status="shortlisted",
            )
            session.add(record)
            session.flush()
        else:
            record.status = "shortlisted"
            record.created_by = entry.created_by
            record.decision_note = entry.decision_note
        return record
