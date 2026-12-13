"""SQLAlchemy repository for persistent candidate profiles."""
from __future__ import annotations

from typing import Callable, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.candidate_profile import CandidateProfile


class CandidateProfileRepository:
    """Persist profiles while reconciling verified resume and source-applicant identities."""
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def get(self, profile_id: str) -> Optional[CandidateProfile]:
        with self.session_factory() as session:
            return session.get(CandidateProfile, profile_id)

    def find_by_source_reference(self, source: str, source_reference: str) -> Optional[CandidateProfile]:
        if not source or not source_reference:
            return None
        with self.session_factory() as session:
            return session.scalar(select(CandidateProfile).where(
                CandidateProfile.source == source, CandidateProfile.source_reference == source_reference,
            ))

    def find_by_resume_sha256(self, digest: str) -> Optional[CandidateProfile]:
        if not digest:
            return None
        with self.session_factory() as session:
            return session.scalar(select(CandidateProfile).where(CandidateProfile.resume_sha256 == digest))

    def find_by_email(self, email: str | None) -> Optional[CandidateProfile]:
        normalized_email = email.strip().casefold() if isinstance(email, str) else ""
        if not normalized_email:
            return None
        with self.session_factory() as session:
            return session.scalar(select(CandidateProfile).where(
                CandidateProfile.normalized_email == normalized_email
            ))

    def find_by_source_applicant_id(self, source: str, applicant_id: str) -> Optional[CandidateProfile]:
        if not source or not applicant_id:
            return None
        with self.session_factory() as session:
            return session.scalar(select(CandidateProfile).where(
                CandidateProfile.source == source,
                CandidateProfile.applicant_id == applicant_id,
            ))

    def list_all(self) -> List[CandidateProfile]:
        with self.session_factory() as session:
            return list(session.scalars(select(CandidateProfile).order_by(CandidateProfile.created_at)))

    def list_search_ready(self) -> List[CandidateProfile]:
        """Return active, successfully parsed profiles for a future retrieval layer."""
        with self.session_factory() as session:
            statement = select(CandidateProfile).where(
                CandidateProfile.extraction_status == "parsed",
                CandidateProfile.profile_status == "active",
            ).order_by(CandidateProfile.created_at)
            return list(session.scalars(statement))

    def upsert(self, profile: CandidateProfile) -> CandidateProfile:
        with self.session_factory() as session:
            try:
                record = self._upsert_in_session(session, profile)
                session.commit()
                session.refresh(record)
                return record
            except Exception:
                session.rollback()
                raise

    def upsert_many(self, profiles: List[CandidateProfile]) -> List[CandidateProfile]:
        """Atomically upsert a validated profile batch in one transaction."""
        with self.session_factory() as session:
            records: List[CandidateProfile] = []
            try:
                for profile in profiles:
                    records.append(self._upsert_in_session(session, profile))
                session.commit()
                for record in records:
                    session.refresh(record)
                return records
            except Exception:
                session.rollback()
                raise

    @staticmethod
    def _find_identity(session: Session, profile: CandidateProfile) -> Optional[CandidateProfile]:
        if profile.resume_sha256:
            record = session.scalar(select(CandidateProfile).where(
                CandidateProfile.resume_sha256 == profile.resume_sha256,
            ))
            if record is not None:
                return record
        if profile.source and profile.applicant_id:
            return session.scalar(select(CandidateProfile).where(
                CandidateProfile.source == profile.source,
                CandidateProfile.applicant_id == profile.applicant_id,
            ))
        return None

    def _upsert_in_session(self, session: Session, profile: CandidateProfile) -> CandidateProfile:
        record = self._find_identity(session, profile)
        if record is None:
            record = CandidateProfile(source=profile.source)
            session.add(record)
            session.flush()
        self._copy_fields(record, profile)
        return record

    @staticmethod
    def _copy_fields(record: CandidateProfile, profile: CandidateProfile) -> None:
        record.source = profile.source
        record.source_reference = profile.source_reference
        record.applicant_id = profile.applicant_id
        record.resume_sha256 = profile.resume_sha256
        record.name = profile.name
        record.email = profile.email
        record.normalized_email = profile.email.strip().casefold() if profile.email else None
        record.phone = profile.phone
        record.skills = list(profile.skills or [])
        record.education = list(profile.education or [])
        record.projects = list(profile.projects or [])
        record.experience = list(profile.experience or [])
        record.cgpa = profile.cgpa
        record.location = profile.location
        record.raw_data = dict(profile.raw_data or {})
        # SQLAlchemy column defaults are applied at INSERT time; transient
        # model instances may still expose None here before persistence.
        record.extraction_status = profile.extraction_status or "parsed"
        record.profile_status = profile.profile_status or "active"
