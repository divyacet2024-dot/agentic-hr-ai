from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class ParsedRequirement:
    """Structured representation of parsed HR hiring requirements."""

    job_role: str
    required_skills: List[str]
    minimum_cgpa: float
    experience: str
    location: str
    education: str


class HRRequirementAgent:
    """Convert raw HR hiring requirement input into standardized structured data."""

    def parse_requirements(self, requirements: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and normalize HR requirements into a clean dictionary."""
        if not isinstance(requirements, dict):
            raise TypeError("Requirements must be provided as a dictionary.")

        try:
            job_role = self._validate_required_string(requirements.get("job_role"), "job_role")
            required_skills = self._validate_skills(requirements.get("required_skills"))
            minimum_cgpa = self._validate_cgpa(
                requirements.get("minimum_cgpa")
                if requirements.get("minimum_cgpa") is not None
                else 0.0
            )
            experience = self._validate_optional_string(requirements.get("experience"), "experience")
            location = self._validate_optional_string(requirements.get("location"), "location")
            education = self._validate_optional_string(requirements.get("education"), "education")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid requirements payload: {exc}") from exc

        parsed = ParsedRequirement(
            job_role=job_role,
            required_skills=required_skills,
            minimum_cgpa=minimum_cgpa,
            experience=experience,
            location=location,
            education=education,
        )

        return {
            "job_role": parsed.job_role,
            "required_skills": parsed.required_skills,
            "minimum_cgpa": parsed.minimum_cgpa,
            "experience": parsed.experience,
            "location": parsed.location,
            "education": parsed.education,
        }

    def _validate_required_string(self, value: Any, field_name: str) -> str:
        if not isinstance(value, str):
            raise TypeError(f"{field_name} must be a string.")

        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{field_name} cannot be empty.")

        return cleaned

    def _validate_optional_string(self, value: Any, field_name: str) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise TypeError(f"{field_name} must be a string.")
        return value.strip()

    def _validate_skills(self, value: Any) -> List[str]:
        if not isinstance(value, list):
            raise TypeError("required_skills must be a list.")

        if not value:
            raise ValueError("required_skills cannot be empty.")

        skills: List[str] = []
        seen = set()
        for skill in value:
            if not isinstance(skill, str):
                raise TypeError("Each skill must be a string.")

            cleaned_skill = skill.strip().lower()
            if not cleaned_skill:
                continue
            if cleaned_skill not in seen:
                seen.add(cleaned_skill)
                skills.append(cleaned_skill)

        if not skills:
            raise ValueError("required_skills must contain at least one valid skill.")

        return skills

    def _validate_cgpa(self, value: Any) -> float:
        if isinstance(value, bool):
            raise TypeError("minimum_cgpa must be a number.")

        try:
            cgpa = float(value)
        except (TypeError, ValueError) as exc:
            raise TypeError("minimum_cgpa must be a number.") from exc

        if cgpa < 0:
            raise ValueError("minimum_cgpa cannot be negative.")

        return cgpa
