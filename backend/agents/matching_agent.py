from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional


class MatchingAgent:
    """Compare a parsed candidate profile against HR requirements and compute a weighted compatibility score.
    
    Supports two modes:
    - V1 (Default): Deterministic keyword-based matching (legacy)
    - V2 (Feature-flagged): 3-Agent Debate powered by Gemini AI
    """

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.use_agentic_v2 = os.getenv("ENABLE_AGENTIC_V2", "false").lower() == "true"
        
        # Lazy load AgenticOrchestrator only when feature flag is enabled
        self._agentic_ai = None
        if self.use_agentic_v2:
            try:
                from agents.agentic_orchestrator import AgenticOrchestrator
                self._agentic_ai = AgenticOrchestrator()
                self.logger.info("Agentic V2 matching enabled")
            except Exception as e:
                self.logger.warning(f"Failed to initialize AgenticOrchestrator: {e}. Falling back to V1.")
                self.use_agentic_v2 = False

    def match_candidate(self, candidate: Dict[str, Any], requirements: Dict[str, Any]) -> Dict[str, Any]:
        """Return a structured match result for a single candidate and requirement set.
        
        Uses V1 (keyword-based) by default, or V2 (3-Agent Debate AI) when ENABLE_AGENTIC_V2=true.
        """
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

        # Prepare job criteria for Agentic V2
        job_criteria = {
            "job_role": requirements.get("job_role", ""),
            "required_skills": required_skills,
            "minimum_cgpa": minimum_cgpa,
            "education": required_education,
            "location": required_location,
            "experience": required_experience,
        }

        # === AGENTIC V2 vs V1 MATCHING ===
        use_agentic = self.use_agentic_v2 and self._agentic_ai is not None
        
        # Initialize V1 defaults
        score = 0.0
        explanation = ""
        missing = []
        questions = []
        bias_flag = False

        if use_agentic:
            # INSIDE the rank_candidates loop (for each resume)
            # ADD THIS BLOCK exactly where you currently calculate the match score
            try:
                # Anonymize PII for the AI (simple version - replace with proper anonymization if needed)
                anonymized_candidate = {
                    "skills": candidate_skills,
                    "education": candidate_education,
                    "experience": candidate_experience,
                    "projects": [str(p) for p in candidate_projects] if candidate_projects else [],
                    "location": candidate_location,
                }
                ai_insight = self._agentic_ai.run_debate(anonymized_candidate, job_criteria)
                
                score = ai_insight.get('final_match_score', 50)
                explanation = ai_insight.get('rationale_summary', 'Agentic analysis complete.')
                missing = ai_insight.get('critical_missing_skills', [])
                questions = ai_insight.get('custom_interview_questions', [])
                bias_flag = ai_insight.get('bias_alert', False)
                self.logger.info(f"Agentic V2 analysis for {candidate_name}: score={score}, bias_alert={bias_flag}")
            except Exception as e:
                # CRITICAL: If new AI fails, silently fallback to OLD logic
                self.logger.warning(f"Agentic V2 failed for {candidate_name}, falling back to legacy. Error: {e}")
                score, explanation, missing = self._legacy_keyword_matcher(candidate, requirements)
                questions = []
                bias_flag = False
        else:
            # This is your ORIGINAL working code path. Keep it exactly as is.
            score, explanation, missing = self._legacy_keyword_matcher(candidate, requirements)
            questions = []
            bias_flag = False

        # Compute V1 metrics for backward compatibility
        matched_skills = self._find_matched_skills(required_skills, candidate_skills)
        v1_missing_skills = [skill for skill in required_skills if skill not in matched_skills]
        
        skills_score = self._score_skills(required_skills, matched_skills)
        education_score = self._score_education(candidate_education, required_education)
        cgpa_score = self._score_cgpa(candidate_cgpa, minimum_cgpa)
        experience_projects_score = self._score_experience_and_projects(candidate_experience, candidate_projects, required_experience)
        location_score = self._score_location(candidate_location, required_location)

        v1_overall_score = round(
            (skills_score * 0.40)
            + (((education_score + cgpa_score) / 2) * 0.30)
            + (experience_projects_score * 0.20)
            + (location_score * 0.10),
            2,
        )
        eligible = v1_overall_score >= 50.0

        remarks = explanation if use_agentic else self._generate_remarks(v1_overall_score, eligible)
        
        # Use V1 score for sorting, but V2 score can be stored separately
        final_score = v1_overall_score  # Keep V1 score for backward compatibility in sorting

        self.logger.info(
            "Resume scoring breakdown for %s | Skills: %.2f | CGPA: %.2f | Experience/Projects: %.2f | Location: %.2f | Final weighted score: %.2f | Eligible: %s | Remarks: %s | Mode: %s",
            candidate_name,
            skills_score,
            cgpa_score,
            experience_projects_score,
            location_score,
            final_score,
            eligible,
            remarks,
            "V2-Agentic" if use_agentic else "V1-Legacy",
        )

        # Append to ranked_list with the new fields
        return {
            "candidate_name": candidate_name,
            "score": final_score,
            "matched_skills": matched_skills,
            "missing_skills": missing if use_agentic else v1_missing_skills,
            "eligible": eligible,
            "remarks": remarks,
            # New V2 fields
            "custom_questions": questions,
            "bias_audit_triggered": bias_flag,
            "agentic_score": score if use_agentic else None,
            "matching_mode": "V2-Agentic" if use_agentic else "V1-Legacy",
        }

    def score_components(self, candidate: Dict[str, Any], requirements: Dict[str, Any]) -> Dict[str, float]:
        """Return reusable 0-100 component scores for AI scoring (Phase 4).

        Exposes the existing rule-based component scorers (skills, education,
        CGPA, experience) so the semantic `AIScoringService` can compose them
        without duplicating logic (Open/Closed Principle). The output uses the
        exact keys expected by `AIScoringService.compute()`.
        """
        required_skills = self._normalize_skills(requirements.get("required_skills"))
        matched_skills = self._find_matched_skills(
            required_skills,
            self._normalize_skills(candidate.get("skills")),
        )
        return {
            "skills": self._score_skills(required_skills, matched_skills),
            "experience": self._score_experience_and_projects(
                self._normalize_text(candidate.get("experience")),
                candidate.get("projects") or [],
                self._normalize_text(requirements.get("experience")),
            ),
            "education": self._score_education(
                self._normalize_text(candidate.get("education")),
                self._normalize_text(requirements.get("education")),
            ),
            "cgpa": self._score_cgpa(
                self._to_float(candidate.get("cgpa")),
                self._to_float(requirements.get("minimum_cgpa")),
            ),
        }

    def _legacy_keyword_matcher(self, candidate: Dict[str, Any], requirements: Dict[str, Any]) -> tuple:
        """Original V1 keyword-based matching logic. Returns (score, explanation, missing_skills)."""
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
        
        explanation = self._generate_remarks(overall_score, overall_score >= 50.0)
        return overall_score, explanation, missing_skills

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
