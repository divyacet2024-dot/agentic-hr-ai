"""Normalization helpers for structured internship applicant data.

These functions transform records supplied by official APIs or enterprise
integrations into the shared ``InternshipApplicant`` model.  They do not fetch
data, scrape websites, or fabricate missing values.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from connectors.models import InternshipApplicant


def _get(raw: Dict[str, Any], keys: List[str], default: Any = None) -> Any:
    """Return the first non-null value present for ``keys``."""
    for key in keys:
        if key in raw and raw[key] is not None:
            return raw[key]
    return default


def _skills(value: Any) -> List[str]:
    """Normalize supplied skill values without inventing any skills."""
    if not value:
        return []
    values = value if isinstance(value, list) else [value]
    return [str(skill).lower().strip() for skill in values if str(skill).strip()]


def _stipend(value: Any) -> Optional[float]:
    """Convert a numeric stipend when supplied; preserve invalid values as absent."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_internshala(raw: Dict[str, Any]) -> InternshipApplicant:
    """Normalize an Internshala applicant record from an official integration."""
    return InternshipApplicant(
        applicant_id=_get(raw, ["applicant_id", "id"], ""),
        source="internshala",
        candidate_name=_get(raw, ["student_name", "name"], ""),
        email=_get(raw, ["student_email", "email"]),
        phone=_get(raw, ["student_phone", "phone"]),
        college=_get(raw, ["college_name", "college"]),
        course=_get(raw, ["course_name", "course"]),
        duration=_get(raw, ["internship_duration", "duration"]),
        stipend=_stipend(_get(raw, ["Stipend", "stipend"])),
        skills=_skills(_get(raw, ["skills", "skill_tags"])),
        status=_get(raw, ["status", "status_value"], "pending"),
        raw_data=raw,
    )


def normalize_aicte(raw: Dict[str, Any]) -> InternshipApplicant:
    """Normalize an AICTE/apprenticeship applicant record when one is supplied."""
    return InternshipApplicant(
        applicant_id=_get(raw, ["applicant_id", "id"], ""),
        source="aicte",
        candidate_name=_get(raw, ["student_name", "name"], ""),
        email=_get(raw, ["student_email", "email"]),
        phone=_get(raw, ["student_phone", "phone"]),
        college=_get(raw, ["college_name", "college"]),
        course=_get(raw, ["programme", "course"]),
        duration=_get(raw, ["duration", "duration_months"]),
        stipend=_stipend(_get(raw, ["stipend", "allowance"])),
        skills=_skills(_get(raw, ["skills", "technical_skills"])),
        status=_get(raw, ["status"], "pending"),
        raw_data=raw,
    )


def normalize_generic(raw: Dict[str, Any], source: str) -> InternshipApplicant:
    """Normalize a structured record from a supported or generic source."""
    source_key = source.lower()
    if source_key == "internshala":
        return normalize_internshala(raw)
    if source_key == "aicte":
        return normalize_aicte(raw)

    return InternshipApplicant(
        applicant_id=_get(raw, ["applicant_id", "id"], ""),
        source=source,
        candidate_name=_get(raw, ["candidate_name", "name"], ""),
        email=_get(raw, ["email"]),
        phone=_get(raw, ["phone"]),
        college=_get(raw, ["college"]),
        course=_get(raw, ["course"]),
        duration=_get(raw, ["duration"]),
        stipend=_stipend(_get(raw, ["stipend"])),
        skills=_skills(_get(raw, ["skills"])),
        status=_get(raw, ["status"], "pending"),
        raw_data=raw,
    )
