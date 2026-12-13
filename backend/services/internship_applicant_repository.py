"""SQLAlchemy repository for the unified internship applicant store."""
from __future__ import annotations

from typing import Callable, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from connectors.models import InternshipApplicant
from models.internship_applicant import InternshipApplicantRecord


class InternshipApplicantRepository:
    """Persist normalized applicants using stable source identity only."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def upsert(self, applicant: InternshipApplicant) -> InternshipApplicantRecord:
        """Insert or update an applicant identified by ``source + applicant_id``.

        Applicants without a source identifier are inserted as separate records;
        their names and unverified emails are never used to infer identity.
        """
        with self.session_factory() as session:
            record = self._find_by_source_identity(session, applicant)
            if record is None:
                record = InternshipApplicantRecord(
                    source=applicant.source,
                    applicant_id=applicant.applicant_id or None,
                    candidate_name=applicant.candidate_name,
                )
                session.add(record)

            self._copy_fields(record, applicant)
            try:
                session.commit()
            except Exception:
                session.rollback()
                raise
            session.refresh(record)
            return record

    def list_all(self) -> List[InternshipApplicantRecord]:
        """Return the current unified applicant store without exposing sessions."""
        with self.session_factory() as session:
            return list(session.scalars(select(InternshipApplicantRecord).order_by(InternshipApplicantRecord.id)))

    def upsert_many(self, applicants: List[InternshipApplicant]) -> List[InternshipApplicantRecord]:
        """Atomically upsert a validated import batch in one transaction."""
        with self.session_factory() as session:
            records: List[InternshipApplicantRecord] = []
            try:
                for applicant in applicants:
                    record = self._find_by_source_identity(session, applicant)
                    if record is None:
                        record = InternshipApplicantRecord(
                            source=applicant.source,
                            applicant_id=applicant.applicant_id or None,
                            candidate_name=applicant.candidate_name,
                        )
                        session.add(record)
                    self._copy_fields(record, applicant)
                    records.append(record)
                session.commit()
                for record in records:
                    session.refresh(record)
                return records
            except Exception:
                session.rollback()
                raise

    @staticmethod
    def _find_by_source_identity(
        session: Session,
        applicant: InternshipApplicant,
    ) -> InternshipApplicantRecord | None:
        if not applicant.source or not applicant.applicant_id:
            return None
        statement = select(InternshipApplicantRecord).where(
            InternshipApplicantRecord.source == applicant.source,
            InternshipApplicantRecord.applicant_id == applicant.applicant_id,
        )
        return session.scalar(statement)

    @staticmethod
    def _copy_fields(record: InternshipApplicantRecord, applicant: InternshipApplicant) -> None:
        record.source = applicant.source
        record.applicant_id = applicant.applicant_id or None
        record.candidate_name = applicant.candidate_name
        record.email = applicant.email
        record.phone = applicant.phone
        record.college = applicant.college
        record.course = applicant.course
        record.duration = applicant.duration
        record.stipend = applicant.stipend
        record.skills = list(applicant.skills)
        record.status = applicant.status
        record.raw_data = dict(applicant.raw_data)
