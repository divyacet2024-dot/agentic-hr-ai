"""Database-backed intake credentials and workflow activity queries."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from sqlalchemy import select

from database import get_session_factory
from models.workflow import IntakeApiKey, WorkflowActivity


class WorkflowService:
    def __init__(self, session_factory=None):
        self.session_factory = session_factory or get_session_factory()

    @staticmethod
    def _key_hash(secret: str) -> str:
        return hashlib.sha256(secret.encode("utf-8")).hexdigest()

    @staticmethod
    def _view_key(record: IntakeApiKey) -> dict:
        return {
            "key_id": record.key_id,
            "key_prefix": record.key_prefix,
            "created_at": record.created_at,
            "revoked_at": record.revoked_at,
        }

    def rotate_key(self, owner_id: str) -> dict:
        secret = "rai_" + secrets.token_urlsafe(32)
        with self.session_factory() as session:
            now = datetime.now(timezone.utc)
            for record in session.scalars(select(IntakeApiKey).where(
                IntakeApiKey.owner_id == owner_id,
                IntakeApiKey.revoked_at.is_(None),
            )):
                record.revoked_at = now
            record = IntakeApiKey(
                owner_id=owner_id,
                key_hash=self._key_hash(secret),
                key_prefix=secret[:12],
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            return {**self._view_key(record), "api_key": secret}

    def list_keys(self, owner_id: str) -> list[dict]:
        with self.session_factory() as session:
            records = session.scalars(select(IntakeApiKey).where(
                IntakeApiKey.owner_id == owner_id,
            ).order_by(IntakeApiKey.created_at.desc()))
            return [self._view_key(record) for record in records]

    def authenticate_key(self, secret: str) -> str | None:
        if not secret or len(secret) > 128:
            return None
        digest = self._key_hash(secret)
        with self.session_factory() as session:
            record = session.scalar(select(IntakeApiKey).where(
                IntakeApiKey.key_hash == digest,
                IntakeApiKey.revoked_at.is_(None),
            ))
            return record.owner_id if record else None

    def record_activity(
        self,
        event_type: str,
        *,
        actor_id: str | None = None,
        requirement_id: str | None = None,
        application_id: str | None = None,
        candidate_profile_id: str | None = None,
        interview_id: str | None = None,
        previous_status: str | None = None,
        new_status: str | None = None,
        details: dict | None = None,
    ) -> dict:
        with self.session_factory() as session:
            record = WorkflowActivity(
                event_type=event_type,
                actor_id=actor_id,
                requirement_id=requirement_id,
                application_id=application_id,
                candidate_profile_id=candidate_profile_id,
                interview_id=interview_id,
                previous_status=previous_status,
                new_status=new_status,
                details=details or {},
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            return self._view_activity(record)

    def list_activity(self, *, owner_id: str | None = None, limit: int = 100) -> list[dict]:
        with self.session_factory() as session:
            statement = select(WorkflowActivity).order_by(WorkflowActivity.created_at.desc())
            if owner_id:
                from models.hiring_requirement import HiringRequirement
                statement = statement.outerjoin(
                    HiringRequirement,
                    WorkflowActivity.requirement_id == HiringRequirement.requirement_id,
                ).where(
                    (WorkflowActivity.actor_id == owner_id)
                    | (HiringRequirement.created_by == owner_id)
                    | (HiringRequirement.hiring_manager_id == owner_id)
                )
            records = session.scalars(statement.limit(max(1, min(limit, 500)))).all()
            return [self._view_activity(record) for record in records]

    @staticmethod
    def _view_activity(record: WorkflowActivity) -> dict:
        return {
            "event_id": record.event_id,
            "type": record.event_type,
            "actor_id": record.actor_id,
            "requirement_id": record.requirement_id,
            "application_id": record.application_id,
            "candidate_profile_id": record.candidate_profile_id,
            "interview_id": record.interview_id,
            "previous_status": record.previous_status,
            "new_status": record.new_status,
            "details": dict(record.details or {}),
            "created_at": record.created_at,
        }


__all__ = ["WorkflowService"]
