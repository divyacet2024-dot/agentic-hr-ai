"""Validate, normalize, and persist structured candidate-search requirements."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.hiring_requirement import HiringRequirement


@dataclass(frozen=True)
class NormalizedCandidateRequirement:
    job_role: Optional[str]
    required_skills: List[str]
    minimum_experience_years: Optional[float]
    location: Optional[str]
    education: Optional[str]
    minimum_cgpa: Optional[float]
    requested_count: Optional[int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_role": self.job_role, "required_skills": list(self.required_skills),
            "minimum_experience_years": self.minimum_experience_years, "location": self.location,
            "education": self.education, "minimum_cgpa": self.minimum_cgpa,
            "requested_count": self.requested_count,
        }

    def to_matching_requirements(self) -> Dict[str, Any]:
        """Adapt optional persistent requirements to the existing matcher contract."""
        return {
            "job_role": self.job_role or "",
            "required_skills": list(self.required_skills),
            "minimum_cgpa": self.minimum_cgpa if self.minimum_cgpa is not None else 0.0,
            "experience": f"{self.minimum_experience_years:g} years" if self.minimum_experience_years is not None else "",
            "location": self.location or "",
            "education": self.education or "",
        }


class CandidateRequirementService:
    """Repository and validation boundary for persisted HR requirements."""
    def __init__(self, session_factory) -> None:
        self.session_factory = session_factory

    def validate(self, payload: Dict[str, Any]) -> NormalizedCandidateRequirement:
        if not isinstance(payload, dict):
            raise ValueError("requirement must be an object")
        job_role = self._optional_text(payload.get("job_role"), "job_role")
        skills = self._skills(payload.get("required_skills", []))
        if not job_role and not skills:
            raise ValueError("job_role or required_skills is required")
        return NormalizedCandidateRequirement(
            job_role=job_role,
            required_skills=skills,
            minimum_experience_years=self._nonnegative_number(payload.get("minimum_experience_years"), "minimum_experience_years"),
            location=self._optional_text(payload.get("location"), "location"),
            education=self._optional_text(payload.get("education"), "education"),
            minimum_cgpa=self._nonnegative_number(payload.get("minimum_cgpa"), "minimum_cgpa"),
            requested_count=self._positive_integer(payload.get("requested_count"), "requested_count"),
        )

    def create(
        self,
        payload: Dict[str, Any],
        *,
        created_by: str,
        created_by_email: str | None = None,
    ) -> HiringRequirement:
        normalized = self.validate(payload)
        with self.session_factory() as session:
            settings = self._interview_settings(payload)
            requirement = HiringRequirement(
                created_by=created_by,
                created_by_email=created_by_email,
                **settings,
            )
            self._copy(requirement, normalized)
            session.add(requirement)
            try:
                session.commit()
                session.refresh(requirement)
                return requirement
            except Exception:
                session.rollback()
                raise

    def update_interview_settings(
        self, requirement_id: str, payload: Dict[str, Any]
    ) -> HiringRequirement:
        settings = self._interview_settings(payload)
        with self.session_factory() as session:
            requirement = session.get(HiringRequirement, requirement_id)
            if requirement is None:
                raise ValueError("requirement_not_found")
            for key, value in settings.items():
                setattr(requirement, key, value)
            try:
                session.commit()
                session.refresh(requirement)
                return requirement
            except Exception:
                session.rollback()
                raise

    @staticmethod
    def _interview_settings(payload: Dict[str, Any]) -> Dict[str, Any]:
        count = payload.get("interview_question_count", 6)
        if isinstance(count, bool) or not isinstance(count, int) or not 3 <= count <= 12:
            raise ValueError("question_count_out_of_range")
        timezone_name = payload.get("timezone") or os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata")
        if not isinstance(timezone_name, str):
            raise ValueError("invalid_job_timezone")
        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("invalid_job_timezone") from exc

        start = payload.get("working_hours_start", "10:00")
        end = payload.get("working_hours_end", "18:00")
        try:
            parsed_start = datetime.strptime(start, "%H:%M").time()
            parsed_end = datetime.strptime(end, "%H:%M").time()
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_working_hours") from exc
        if parsed_start >= parsed_end:
            raise ValueError("invalid_working_hours")
        recipients = payload.get("report_recipients", [])
        if not isinstance(recipients, list) or any(not isinstance(item, str) for item in recipients):
            raise ValueError("report_recipients_must_be_a_list")
        manager_id = payload.get("hiring_manager_id")
        if manager_id is not None and (not isinstance(manager_id, str) or not manager_id.strip()):
            raise ValueError("hiring_manager_must_be_authorized_hr")
        settings = {
            "hiring_manager_id": manager_id.strip() if manager_id else None,
            "report_recipients": recipients,
            "interview_question_count": count,
            "timezone": timezone_name.strip(),
            "working_hours_start": start,
            "working_hours_end": end,
        }
        if "is_public" in payload:
            is_public = payload["is_public"]
            if not isinstance(is_public, bool):
                raise ValueError("is_public_must_be_boolean")
            settings["is_public"] = is_public
        if "job_description" in payload:
            description = payload["job_description"]
            if description is not None and not isinstance(description, str):
                raise ValueError("job_description_must_be_text")
            if isinstance(description, str) and len(description) > 10_000:
                raise ValueError("job_description_too_long")
            settings["job_description"] = description.strip() if isinstance(description, str) else None
        return settings

    def get(self, requirement_id: str, *, owner_id: str | None = None) -> Optional[HiringRequirement]:
        with self.session_factory() as session:
            requirement = session.get(HiringRequirement, requirement_id)
            if requirement is not None and owner_id and owner_id not in {requirement.created_by, requirement.hiring_manager_id}:
                return None
            return requirement

    def list_owned(self, owner_id: str, *, include_inactive: bool = False) -> List[HiringRequirement]:
        with self.session_factory() as session:
            statement = select(HiringRequirement).where(
                (HiringRequirement.created_by == owner_id)
                | (HiringRequirement.hiring_manager_id == owner_id)
            )
            if not include_inactive:
                statement = statement.where(HiringRequirement.status == "active")
            return list(session.scalars(statement.order_by(HiringRequirement.created_at.desc())))

    def list_active(self, *, owner_id: str | None = None) -> List[HiringRequirement]:
        with self.session_factory() as session:
            return list(session.scalars(
                select(HiringRequirement)
                .where(HiringRequirement.status == "active")
                .where(
                    (HiringRequirement.created_by == owner_id)
                    | (HiringRequirement.hiring_manager_id == owner_id)
                    if owner_id is not None else True
                )
                .order_by(HiringRequirement.created_at.desc())
            ))

    def normalize_record(self, requirement: HiringRequirement) -> NormalizedCandidateRequirement:
        return NormalizedCandidateRequirement(
            job_role=requirement.job_role, required_skills=list(requirement.required_skills or []),
            minimum_experience_years=requirement.minimum_experience_years, location=requirement.location,
            education=requirement.education, minimum_cgpa=requirement.minimum_cgpa,
            requested_count=requirement.requested_count,
        )

    @staticmethod
    def _copy(record: HiringRequirement, value: NormalizedCandidateRequirement) -> None:
        record.job_role = value.job_role
        record.required_skills = list(value.required_skills)
        record.minimum_experience_years = value.minimum_experience_years
        record.location = value.location
        record.education = value.education
        record.minimum_cgpa = value.minimum_cgpa
        record.requested_count = value.requested_count
        record.normalized_requirement = value.to_dict()

    @staticmethod
    def _optional_text(value: Any, field: str) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"{field} must be a string")
        cleaned = value.strip()
        return cleaned or None

    @staticmethod
    def _skills(value: Any) -> List[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("required_skills must be a list")
        result: List[str] = []
        seen = set()
        for item in value:
            if not isinstance(item, str):
                raise ValueError("required_skills entries must be strings")
            cleaned = item.strip().lower()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return result

    @staticmethod
    def _nonnegative_number(value: Any, field: str) -> Optional[float]:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError(f"{field} must be a non-negative number")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field} must be a non-negative number") from exc
        if number < 0:
            raise ValueError(f"{field} must be a non-negative number")
        return number

    @staticmethod
    def _positive_integer(value: Any, field: str) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{field} must be a positive integer")
        return value
