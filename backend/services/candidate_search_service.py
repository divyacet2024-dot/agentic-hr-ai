"""Search persisted profiles before reusing the existing matching/ranking boundary."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from agents.matching_agent import MatchingAgent
from agents.ranking_agent import RankingAgent
from models.candidate_profile import CandidateProfile
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import NormalizedCandidateRequirement

_EMAIL_TEXT_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_TEXT_RE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)")


class CandidateSearchService:
    """Deterministically filter stored profiles, then use existing match/rank agents."""
    def __init__(self, profile_repository: CandidateProfileRepository,
                 matching_agent: Optional[MatchingAgent] = None,
                 ranking_agent: Optional[RankingAgent] = None) -> None:
        self.profile_repository = profile_repository
        self.matching_agent = matching_agent or MatchingAgent()
        self.ranking_agent = ranking_agent or RankingAgent()

    def search(
        self,
        requirement: NormalizedCandidateRequirement,
        *,
        candidate_profile_ids: Optional[set[str]] = None,
    ) -> Dict[str, Any]:
        profiles = [
            profile for profile in self.profile_repository.list_search_ready()
            if (candidate_profile_ids is None or profile.profile_id in candidate_profile_ids)
            and self._matches_filters(profile, requirement)
        ]
        matching_requirements = self.matching_requirements_for_scoring(requirement)
        matched: List[Dict[str, Any]] = []
        lookup: Dict[str, CandidateProfile] = {}
        for profile in profiles:
            candidate = self.profile_to_matching_input(profile, requirement)
            # Ranking normalizes the existing matcher alias; retain a
            # case-insensitive bridge without changing matching/ranking logic.
            lookup[candidate["name"].casefold()] = profile
            matched.append(self.matching_agent.match_candidate(candidate, matching_requirements))
        ranked = self.ranking_agent.rank_candidates(matched).get("ranked_candidates", [])
        candidates = [self._response_item(lookup[item["candidate_name"].casefold()], item) for item in ranked]
        if requirement.requested_count is not None:
            candidates = candidates[:requirement.requested_count]
        return {"total_candidates": len(profiles), "ranked_candidates": candidates}

    @staticmethod
    def profile_to_matching_input(
        profile: CandidateProfile,
        requirement: Optional[NormalizedCandidateRequirement] = None,
    ) -> Dict[str, Any]:
        """Remove direct identifiers and expose location only as a job-fit category."""
        location = None
        if requirement and requirement.location:
            candidate_location = (profile.location or "").casefold()
            required_location = requirement.location.casefold()
            location = (
                "targetmatch"
                if required_location in candidate_location
                else "targetmismatch"
            )
        return {
            "name": f"Candidate {profile.profile_id[:8]}",
            "skills": CandidateSearchService._anonymize_values(profile.skills, profile),
            "education": CandidateSearchService._anonymize_values(profile.education, profile),
            "projects": CandidateSearchService._anonymize_values(profile.projects, profile),
            "experience": CandidateSearchService._anonymize_values(profile.experience, profile),
            "cgpa": profile.cgpa, "location": location, "resume_source": profile.source,
        }

    @staticmethod
    def matching_requirements_for_scoring(
        requirement: NormalizedCandidateRequirement,
    ) -> Dict[str, Any]:
        matching_requirements = requirement.to_matching_requirements()
        if requirement.location:
            matching_requirements["location"] = "targetmatch"
        return matching_requirements

    @staticmethod
    def _anonymize_values(values: List[str] | None, profile: CandidateProfile) -> List[str]:
        identifiers = [
            value for value in (profile.name, profile.email, profile.phone)
            if isinstance(value, str) and value.strip()
        ]
        anonymized = []
        for value in values or []:
            if not isinstance(value, str):
                continue
            text = _EMAIL_TEXT_RE.sub("[REDACTED]", value)
            text = _PHONE_TEXT_RE.sub("[REDACTED]", text)
            for identifier in identifiers:
                text = re.sub(
                    rf"(?<!\w){re.escape(identifier)}(?!\w)",
                    "[REDACTED]",
                    text,
                    flags=re.IGNORECASE,
                )
            anonymized.append(text)
        return anonymized

    def _matches_filters(self, profile: CandidateProfile, requirement: NormalizedCandidateRequirement) -> bool:
        skills = {str(skill).strip().lower() for skill in profile.skills or [] if str(skill).strip()}
        required_skills = {
            str(skill).strip().lower()
            for skill in requirement.required_skills
            if str(skill).strip()
        }
        if required_skills and not required_skills.issubset(skills):
            return False
        if requirement.minimum_experience_years is not None:
            years = self._explicit_experience_years(profile.experience)
            if years is None or years < requirement.minimum_experience_years:
                return False
        if requirement.location and (not profile.location or requirement.location.casefold() not in profile.location.casefold()):
            return False
        if requirement.education:
            education = " ".join(profile.education or []).casefold()
            if not education or requirement.education.casefold() not in education:
                return False
        if requirement.minimum_cgpa is not None and (profile.cgpa is None or profile.cgpa < requirement.minimum_cgpa):
            return False
        return True

    @staticmethod
    def _explicit_experience_years(experience: List[str]) -> Optional[float]:
        values: List[float] = []
        for item in experience or []:
            match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:\+\s*)?(?:years?|yrs?)\b", str(item), re.IGNORECASE)
            if match:
                values.append(float(match.group(1)))
        return max(values) if values else None

    @staticmethod
    def _response_item(profile: CandidateProfile, ranked: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "candidate_id": profile.profile_id, "name": profile.name,
            "skills": list(profile.skills or []), "experience": list(profile.experience or []),
            "education": list(profile.education or []), "cgpa": profile.cgpa,
            "location": profile.location, "source": profile.source,
            "score": ranked.get("score"), "rank": ranked.get("rank"),
            "matched_skills": ranked.get("matched_skills", []),
            "missing_skills": ranked.get("missing_skills", []),
            "explanation": ranked.get("explanation"), "remarks": ranked.get("remarks"),
        }
