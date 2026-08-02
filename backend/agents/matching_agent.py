from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional


class MatchingAgent:
    """Compare a parsed candidate profile against HR requirements and compute a weighted compatibility score."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def match_candidate(self, candidate: Dict[str, Any], requirements: Dict[str, Any]) -> Dict[str, Any]:
        """Return a structured match result for a single candidate and requirement set."""
        if not isinstance(candidate, dict):
            raise TypeError("Candidate must be a dictionary.")
        if not isinstance(requirements, dict):
            raise TypeError("Requirements must be a dictionary.")

        candidate_name = self._normalize_text(candidate.get("name")) or "Unknown"
        candidate_skills = self._normalize_skills(candidate.get("skills"))
        required_skills = self._normalize_skills(requirements.get("required_skills"))
        candidate_cgpa = self._to_float(candidate.get("cgpa"))
        minimum_cgpa = self._to_float(requirements.get("minimum_cgpa"))
        candidate_education = self._normalize_text(candidate.get("education"))
        required_education = self._normalize_text(requirements.get("education"))
        candidate_location = self._normalize_text(candidate.get("location"))
        required_location = self._normalize_text(requirements.get("location"))
        candidate_experience = self._normalize_text(candidate.get("experience"))
        required_experience = self._normalize_text(requirements.get("experience"))
        candidate_projects = candidate.get("projects") or []

        matched_skills = self._find_matched_skills(required_skills, candidate_skills)
        missing_skills = [skill for skill in required_skills if skill not in matched_skills]

        skills_score = self._score_skills(required_skills, matched_skills)
        education_score = self._score_education(candidate_education, required_education)
        cgpa_score = self._score_cgpa(candidate_cgpa, minimum_cgpa)
        experience_projects_score = self._score_experience_and_projects(candidate_experience, candidate_projects, required_experience)
        location_score = self._score_location(candidate_location, required_location)

        overall_score = round(
            (skills_score * 0.40)
            + (((education_score + cgpa_score) / 2) * 0.30)
            + (experience_projects_score * 0.20)
            + (location_score * 0.10),
            2,
        )
        eligible = overall_score >= 50.0

        remarks = self._generate_remarks(overall_score, eligible)
        self.logger.info(
            "Resume scoring breakdown for %s | Skills: %.2f | CGPA: %.2f | Experience/Projects: %.2f | Location: %.2f | Final weighted score: %.2f | Eligible: %s | Remarks: %s",
            candidate_name,
            skills_score,
            cgpa_score,
            experience_projects_score,
            location_score,
            overall_score,
            eligible,
            remarks,
        )

        return {
            "candidate_name": candidate_name,
            "score": overall_score,
            "matched_skills": matched_skills,
            "missing_skills": missing_skills,
            "eligible": eligible,
            "remarks": remarks,
        }

    def _normalize_skills(self, skills: Any) -> List[str]:
        if skills is None:
            return []
        if not isinstance(skills, list):
            raise TypeError("Skills must be provided as a list.")

        normalized: List[str] = []
        seen = set()
        for skill in skills:
            if not isinstance(skill, str):
                continue
            cleaned = self._normalize_text(skill)
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                normalized.append(cleaned)
        return normalized

    def _normalize_text(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            return str(value)
        cleaned = value.strip()
        return cleaned.lower() if cleaned else None

    def _to_float(self, value: Any) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _find_matched_skills(self, required_skills: List[str], candidate_skills: List[str]) -> List[str]:
        matched: List[str] = []
        for required_skill in required_skills:
            if any(self._keyword_match(required_skill, candidate_skill) for candidate_skill in candidate_skills):
                matched.append(required_skill)
        return matched

    def _keyword_match(self, required_skill: str, candidate_skill: str) -> bool:
        if not required_skill or not candidate_skill:
            return False
        if required_skill in candidate_skill or candidate_skill in required_skill:
            return True

        required_tokens = set(re.findall(r"[a-z0-9]+", required_skill.lower()))
        candidate_tokens = set(re.findall(r"[a-z0-9]+", candidate_skill.lower()))
        return bool(required_tokens & candidate_tokens)

    def _score_skills(self, required_skills: List[str], matched_skills: List[str]) -> float:
        if not required_skills:
            return 100.0
        if not matched_skills:
            return 0.0
        return round((len(matched_skills) / len(required_skills)) * 100, 2)

    def _score_education(self, candidate_education: Optional[str], required_education: Optional[str]) -> float:
        if not required_education:
            return 100.0
        if not candidate_education:
            return 50.0

        if required_education in candidate_education or candidate_education in required_education:
            return 100.0

        required_tokens = set(re.findall(r"[a-z0-9]+", required_education.lower()))
        candidate_tokens = set(re.findall(r"[a-z0-9]+", candidate_education.lower()))
        if not required_tokens:
            return 0.0

        overlap = len(required_tokens & candidate_tokens)
        return round((overlap / len(required_tokens)) * 100, 2)

    def _score_cgpa(self, candidate_cgpa: Optional[float], minimum_cgpa: Optional[float]) -> float:
        if minimum_cgpa is None:
            return 100.0 if candidate_cgpa is not None else 0.0
        if candidate_cgpa is None:
            return 50.0
        if candidate_cgpa >= minimum_cgpa:
            return 100.0
        if minimum_cgpa <= 0:
            return 0.0
        return round((candidate_cgpa / minimum_cgpa) * 100, 2)

    def _score_experience_and_projects(
        self,
        candidate_experience: Optional[str],
        candidate_projects: List[Any],
        required_experience: Optional[str],
    ) -> float:
        if not required_experience:
            return 100.0 if candidate_experience or candidate_projects else 0.0

        experience_score = 0.0
        if candidate_experience:
            experience_score = self._score_text_similarity(candidate_experience, required_experience)

        project_score = 100.0 if candidate_projects else 0.0
        return round((experience_score + project_score) / 2, 2)

    def _score_location(self, candidate_location: Optional[str], required_location: Optional[str]) -> float:
        if not required_location:
            return 100.0
        if not candidate_location:
            return 0.0
        if required_location in candidate_location or candidate_location in required_location:
            return 100.0

        required_tokens = set(re.findall(r"[a-z0-9]+", required_location.lower()))
        candidate_tokens = set(re.findall(r"[a-z0-9]+", candidate_location.lower()))
        if not required_tokens:
            return 0.0
        overlap = len(required_tokens & candidate_tokens)
        return round((overlap / len(required_tokens)) * 100, 2)

    def _score_text_similarity(self, candidate_value: str, required_value: str) -> float:
        if not candidate_value or not required_value:
            return 0.0
        if required_value in candidate_value or candidate_value in required_value:
            return 100.0

        required_tokens = set(re.findall(r"[a-z0-9]+", required_value.lower()))
        candidate_tokens = set(re.findall(r"[a-z0-9]+", candidate_value.lower()))
        if not required_tokens:
            return 0.0
        overlap = len(required_tokens & candidate_tokens)
        return round((overlap / len(required_tokens)) * 100, 2)

    def _generate_remarks(self, score: float, eligible: bool) -> str:
        if eligible and score >= 80:
            return "Excellent match"
        if eligible and score >= 60:
            return "Good match"
        if eligible:
            return "Fair match"
        return "Needs improvement"
