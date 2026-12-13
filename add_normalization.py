"""Normalization layer for internship applicant data across sources.

Maps raw internship data from different sources (Internshala, AICTE, etc.)
to the common `InternshipApplicant` model.

DO NOT perform any scraping, browser automation, or login.
Only structured JSON/CSV data received via official API endpoints.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from connectors.models import InternshipApplicant


def _get(d: Dict[str, Any], keys: List[str], default: Any = None) -> Any:
    """Return the first value found for any of the given keys."""
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def normalize_internshala(raw: Dict[str, Any]) -> InternshipApplicant:
    """Normalize an Internshala internship applicant dict into InternshipApplicant.

    Expected raw keys (non-exhaustive):
        - 'applicant_id' or 'id'
        - 'student_name' or 'name'
        - 'student_email' or 'email'
        - 'college_name' or 'college'
        - 'course_name' or 'course'
        - 'internship_duration' or 'duration'
        - 'Stipend' or 'stipend'
        - 'skills' or 'skill_tags'
        - 'status' or 'status_value'
    """
    applicant_id = raw.get("applicant_id") or raw.get("id") or ""
    candidate_name = _get(raw, ["student_name", "name"]) or ""
    email = _get(raw, ["student_email", "email"])
    college = _get(raw, ["college_name", "college"])
    course = _get(raw, ["course_name", "course"])
    duration = _get(raw, ["internship_duration", "duration"])
    stipend_raw = _get(raw, ["Stipend", "stipend"])
    stipend = float(stipend_raw) if stipend_raw is not None else None
    skills_raw = raw.get("skills") or raw.get("skill_tags") or []
    skills = (
        [str(s).lower().strip() for s in (skills_raw if isinstance(skills_raw, list) else [skills_raw])]
        if skills_raw
        else []
    )
    status = raw.get("status", "pending")

    return InternshipApplicant(
        applicant_id=applicant_id,
        source="internshala",
        candidate_name=candidate_name,
        email=email,
        college=college,
        course=course,
        duration=duration,
        stipend=stipend,
        skills=skills,
        status=status,
        raw_data=raw,
    )


def normalize_aicte(raw: Dict[str, Any]) -> InternshipApplicant:
    """Normalize an AICTE/apprenticeship applicant dict into InternshipApplicant.

    Expected raw keys (non-exhaustive):
        - 'applicant_id' or 'id'
        - 'student_name' or 'name'
        - 'college_name' or 'college'
        - 'programme' or 'course'
        - 'duration' or 'duration_months'
        - 'stipend' or 'allowance'
        - 'skills' or 'technical_skills'
    """
    def _get(d: Dict[str, Any], keys: List[str], default: Any = None) -> Any:
        for k in keys:
            if k in d and d[k] is not None:
                return d[k]
        return default

    applicant_id = raw.get("applicant_id") or raw.get("id") or ""
    candidate_name = _get(raw, ["student_name", "name"]) or ""
    college = _get(raw, ["college_name", "college"])
    course = _get(raw, ["programme", "course"])
    duration = _get(raw, ["duration", "duration_months"])
    stipend_raw = _get(raw, ["stipend", "allowance"])
    stipend = float(stipend_raw) if stipend_raw is not None else None
    skills_raw = _get(raw, ["skills", "technical_skills"])
    skills = (
        [str(s).lower().strip() for s in (skills_raw if isinstance(skills_raw, list) else [skills_raw])]
        if skills_raw
        else []
    )

    return InternshipApplicant(
        applicant_id=applicant_id,
        source="aicte",
        candidate_name=candidate_name,
        college=college,
        course=course,
        duration=duration,
        stipend=stipend,
        skills=skills,
        status="pending",
        raw_data=raw,
    )


def normalize_generic(raw: Dict[str, Any], source: str) -> InternshipApplicant:
    """Normalize raw data from an arbitrary source into InternshipApplicant.

    Uses source-specific field mapping via a simple registry.
    Falls back to best-effort extraction when keys are absent.
    """
    source_lower = source.lower()

    if source_lower == "internshala":
        return normalize_internshala(raw)
    if source_lower == "aicte":
        return normalize_aicte(raw)

    # Generic fallback: try common field names
    applicant_id = raw.get("applicant_id") or raw.get("id") or ""
    candidate_name = raw.get("candidate_name") or raw.get("name") or ""
    email = raw.get("email")
    college = raw.get("college")
    course = raw.get("course")
    duration = raw.get("duration")
    stipend_raw = raw.get("stipend")
    stipend = float(stipend_raw) if stipend_raw is not None else None
    skills_raw = raw.get("skills")
    skills = (
        [str(s).lower().strip() for s in (skills_raw if isinstance(skills_raw, list) else [skills_raw])]
        if skills_raw
        else []
    )

    return InternshipApplicant(
        applicant_id=applicant_id,
        source=source,
        candidate_name=candidate_name,
        email=email,
        college=college,
        course=course,
        duration=duration,
        stipend=stipend,
        skills=skills,
        status=raw.get("status", "pending"),
        raw_data=raw,
    )