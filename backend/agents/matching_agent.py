from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional

# Evidence statuses for requirement evaluation
STATUS_MATCHED = "MATCHED"
STATUS_NOT_FOUND = "NOT_FOUND"
STATUS_UNKNOWN = "UNKNOWN"


def _classify_evaluation(eval_result: Dict[str, Any]) -> str:
    """Classify an evaluation result into matched/not_found/uncertain category."""
    status = eval_result.get("status")
    if status == STATUS_MATCHED:
        return "matched"
    if status == STATUS_NOT_FOUND:
        return "not_found"
    return "uncertain"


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

    def _get_evidence_source(self, candidate: Dict[str, Any]) -> str:
        """Determine the evidence source from the candidate data origin.

        Returns one of: resume_parsing, manual_hr_entry, both
        """
        resume_source = candidate.get("resume_source")
        data_origin = candidate.get("data_origin")
        
        has_resume = resume_source is not None and resume_source != "encrypted_unreadable"
        is_manual = data_origin == "manual_hr_entry" or resume_source == "manual_entry"
        
        if has_resume and is_manual:
            return "both"
        if is_manual:
            return "manual_hr_entry"
        if has_resume:
            return "resume_parsing"
        return "resume_parsing"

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
        
        # === EVIDENCE-BASED REQUIREMENT EVALUATIONS ===
        # Evaluate each HR requirement individually as MATCHED/NOT_FOUND/UNKNOWN
        # with supporting evidence. This preserves backward compatibility while
        # adding the evidence model required for Phase 2.2.
        
        # Skills: evaluate each required skill individually
        evidence_source = self._get_evidence_source(candidate)
        skill_evaluations: List[Dict[str, Any]] = []
        for skill in required_skills:
            # Check if this skill was matched using the existing keyword matching
            is_matched = any(self._keyword_match(skill, cs) for cs in candidate_skills)
            if is_matched:
                eval_result = self._evaluate_requirement(
                    candidate_value=skill,
                    required_value=skill,
                    field_name="skills",
                    candidate_key=skill,
                    candidate=candidate,
                    requirements=requirements,
                    evidence_source=evidence_source,
                )
            else:
                # Skill not found in resume - NOT_FOUND does NOT mean candidate lacks the skill
                eval_result = self._evaluate_requirement(
                    candidate_value="not found in resume",
                    required_value=skill,
                    field_name="skills",
                    candidate_key=skill,
                    candidate=candidate,
                    requirements=requirements,
                    evidence_source=evidence_source,
                )
            skill_evaluations.append(eval_result)
        
        # Education evaluation
        evidence_source = self._get_evidence_source(candidate)
        education_eval = self._evaluate_requirement(
            candidate_value=candidate_education,
            required_value=required_education,
            field_name="education",
            candidate_key=candidate.get("education"),
            candidate=candidate,
            requirements=requirements,
            evidence_source=evidence_source,
        )
        
        # CGPA evaluation
        cgpa_eval = self._evaluate_requirement(
            candidate_value=candidate_cgpa,
            required_value=minimum_cgpa,
            field_name="cgpa",
            candidate_key=candidate.get("cgpa"),
            candidate=candidate,
            requirements=requirements,
            evidence_source=evidence_source,
        )
        
        # Experience evaluation
        experience_eval = self._evaluate_requirement(
            candidate_value=candidate_experience,
            required_value=required_experience,
            field_name="experience",
            candidate_key=candidate.get("experience"),
            candidate=candidate,
            requirements=requirements,
            evidence_source=evidence_source,
        )
        
        # Location evaluation
        location_eval = self._evaluate_requirement(
            candidate_value=candidate_location,
            required_value=required_location,
            field_name="location",
            candidate_key=candidate.get("location"),
            candidate=candidate,
            requirements=requirements,
            evidence_source=evidence_source,
        )
        
        # Phase 2.2 evidence-based requirement evaluations
        # Skills are evaluated individually per requirement #10
        skill_evals_for_return: List[Dict[str, Any]] = []
        for eval in skill_evaluations:
            if eval.get("field") == "skills":
                skill_evals_for_return.append(eval)
        
        requirement_evaluations: List[Dict[str, Any]] = (
            skill_evals_for_return
            + [education_eval, cgpa_eval, experience_eval, location_eval]
        )
        
        # Generate structured explanation using existing requirement_evaluations
        explanation = self._generate_candidate_explanation(
            candidate=candidate,
            requirements=requirements,
            requirement_evaluations=requirement_evaluations,
            score=v1_overall_score,
        )
        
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
            # Phase 2.2 evidence-based requirement evaluations
            "requirement_evaluations": requirement_evaluations,
            # Phase 2.2 explanation
            "explanation": explanation,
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
        if minimum_cgpa is None or minimum_cgpa <= 0:
            return 100.0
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
            return 100.0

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

    def _evaluate_requirement(
        self,
        candidate_value: Any,
        required_value: Any,
        field_name: str,
        candidate_key: str,
        candidate: Dict[str, Any],
        requirements: Dict[str, Any],
        evidence_source: str,
    ) -> Dict[str, Any]:
        """Evaluate a single candidate requirement and return MATCHED/NOT_FOUND/UNKNOWN with evidence.

        Rules:
        - If candidate_value contains required_value (case-insensitive substring or token overlap): MATCHED
        - If candidate was successfully parsed but required info is absent: NOT_FOUND
        - If parsing failed or data is unreliable: UNKNOWN
        - NEVER interpret "not mentioned" as "candidate does not have the skill"
        """
        # Normalize values for comparison
        cand_norm = self._normalize_text(candidate_value) if candidate_value else None
        req_norm = self._normalize_text(required_value) if required_value else None

        evidence_parts: List[str] = []
        status: Optional[str] = None
        candidate_value_display: Optional[str] = None

        # --- CGPA ---
        if field_name == "cgpa":
            if req_norm is None:
                status = STATUS_MATCHED  # No CGPA requirement specified
                candidate_value_display = str(candidate_value) if candidate_value else "not specified"
                evidence_parts.append(f"CGPA requirement not specified")
            elif cand_norm is None:
                # Candidate has no CGPA but requirement exists
                status = STATUS_NOT_FOUND
                candidate_value_display = "not found in resume"
                evidence_parts.append("CGPA not present in resume")
            else:
                # Both exist - check if candidate meets requirement
                try:
                    cand_cgpa = float(cand_norm)
                    req_cgpa = float(req_norm)
                    if cand_cgpa >= req_cgpa:
                        status = STATUS_MATCHED
                        candidate_value_display = f"{cand_norm}"
                        evidence_parts.append(f"CGPA {cand_norm} meets requirement {req_norm}")
                    else:
                        status = STATUS_NOT_FOUND
                        candidate_value_display = f"{cand_norm} (below requirement {req_norm})"
                        evidence_parts.append(f"CGPA {cand_norm} below requirement {req_norm}")
                except (ValueError, TypeError):
                    status = STATUS_UNKNOWN
                    candidate_value_display = cand_norm or "invalid format"
                    evidence_parts.append(f"CGPA format unparseable: {cand_norm}")

        # --- Education ---
        elif field_name == "education":
            if req_norm is None:
                status = STATUS_MATCHED
                candidate_value_display = candidate_key or "not specified"
                evidence_parts.append("No education requirement specified")
            elif cand_norm is None:
                status = STATUS_NOT_FOUND
                candidate_value_display = "not found in resume"
                evidence_parts.append("Education not present in resume")
            else:
                # Check if required education is contained in candidate education
                if req_norm in cand_norm or cand_norm in req_norm:
                    status = STATUS_MATCHED
                    candidate_value_display = cand_norm
                    evidence_parts.append(f"Required education '{req_norm}' found in candidate education '{cand_norm}'")
                else:
                    # Check token overlap
                    req_tokens = set(re.findall(r"[a-z0-9]+", req_norm))
                    cand_tokens = set(re.findall(r"[a-z0-9]+", cand_norm))
                    if req_tokens and req_tokens & cand_tokens:
                        status = STATUS_MATCHED
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Token overlap between required '{req_norm}' and candidate '{cand_norm}': "
                            f"{req_tokens & cand_tokens}"
                        )
                    else:
                        status = STATUS_NOT_FOUND
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Required education '{req_norm}' not found in candidate education '{cand_norm}'"
                        )

        # --- Skills (individual skill evaluation) ---
        elif field_name == "skills":
            # Skills are evaluated individually - check if this skill was matched
            # is_matched is determined by the caller using _keyword_match
            # If matched: MATCHED; if not found: NOT_FOUND (not UNKNOWN per Phase 2.2)
            # NEVER interpret "not mentioned" as "candidate does not have the skill"
            # The is_matched parameter should be passed from the caller
            # For now, default based on whether candidate_value contains required_value
            if candidate_value and required_value:
                cand_norm = self._normalize_text(candidate_value)
                req_norm = self._normalize_text(required_value)
                if cand_norm and req_norm and (req_norm in cand_norm or cand_norm in req_norm):
                    status = STATUS_MATCHED
                    candidate_value_display = cand_norm
                    evidence_parts.append(f"Skill '{cand_norm}' matches requirement '{req_norm}'")
                else:
                    # Token overlap check
                    req_tokens = set(re.findall(r"[a-z0-9]+", req_norm)) if req_norm else set()
                    cand_tokens = set(re.findall(r"[a-z0-9]+", cand_norm)) if cand_norm else set()
                    if req_tokens and req_tokens & cand_tokens:
                        status = STATUS_MATCHED
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Skill token overlap: requirement '{req_norm}' ∩ candidate '{cand_norm}' = {req_tokens & cand_tokens}"
                        )
                    else:
                        status = STATUS_NOT_FOUND
                        candidate_value_display = cand_norm or "not found"
                        evidence_parts.append(
                            f"Skill '{cand_norm}' not found in candidate skills (not mentioned does not mean candidate lacks the skill)"
                        )
            else:
                status = STATUS_UNKNOWN
                candidate_value_display = str(candidate_value) if candidate_value else "none"
                evidence_parts.append("Skills evaluation: insufficient data")

        # --- Experience ---
        elif field_name == "experience":
            if req_norm is None:
                status = STATUS_MATCHED
                candidate_value_display = candidate_key or "not specified"
                evidence_parts.append("No experience requirement specified")
            elif cand_norm is None:
                status = STATUS_NOT_FOUND
                candidate_value_display = "not found in resume"
                evidence_parts.append("Experience not present in resume")
            else:
                # Check substring match or token overlap
                if req_norm in cand_norm or cand_norm in req_norm:
                    status = STATUS_MATCHED
                    candidate_value_display = cand_norm
                    evidence_parts.append(f"Experience '{cand_norm}' matches requirement '{req_norm}'")
                else:
                    req_tokens = set(re.findall(r"[a-z0-9]+", req_norm))
                    cand_tokens = set(re.findall(r"[a-z0-9]+", cand_norm))
                    if req_tokens and req_tokens & cand_tokens:
                        status = STATUS_MATCHED
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Experience token overlap: requirement '{req_norm}' ∩ candidate '{cand_norm}' = {req_tokens & cand_tokens}"
                        )
                    else:
                        status = STATUS_NOT_FOUND
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Experience '{cand_norm}' does not match requirement '{req_norm}'"
                        )

        # --- Location ---
        elif field_name == "location":
            if req_norm is None:
                status = STATUS_MATCHED
                candidate_value_display = candidate_key or "not specified"
                evidence_parts.append("No location requirement specified")
            elif cand_norm is None:
                status = STATUS_NOT_FOUND
                candidate_value_display = "not found in resume"
                evidence_parts.append("Location not present in resume")
            else:
                if req_norm in cand_norm or cand_norm in req_norm:
                    status = STATUS_MATCHED
                    candidate_value_display = cand_norm
                    evidence_parts.append(f"Location '{cand_norm}' matches requirement '{req_norm}'")
                else:
                    req_tokens = set(re.findall(r"[a-z0-9]+", req_norm))
                    cand_tokens = set(re.findall(r"[a-z0-9]+", cand_norm))
                    if req_tokens and req_tokens & cand_tokens:
                        status = STATUS_MATCHED
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Location token overlap: '{req_norm}' ∩ '{cand_norm}' = {req_tokens & cand_tokens}"
                        )
                    else:
                        status = STATUS_NOT_FOUND
                        candidate_value_display = cand_norm
                        evidence_parts.append(
                            f"Location '{cand_norm}' does not match requirement '{req_norm}'"
                        )

        # Default fallback
        if status is None:
            status = STATUS_UNKNOWN
            candidate_value_display = str(candidate_value) if candidate_value else "unknown"
            evidence_parts.append("Default UNKNOWN status")

        evidence = "; ".join(evidence_parts)

        return {
            "field": field_name,
            "requirement": required_value,
            "candidate_value": candidate_value_display,
            "status": status,
            "evidence": evidence,
            "evidence_source": evidence_source,
        }

    def _generate_candidate_explanation(
        self,
        candidate: Dict[str, Any],
        requirements: Dict[str, Any],
        requirement_evaluations: List[Dict[str, Any]],
        score: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Generate a structured, evidence-based explanation for a candidate.

        Uses the existing requirement_evaluations from match_candidate() to
        produce an explanation with NO hallucinated information. Every claim
        traces back to a specific requirement evaluation.

        Returns a dict with keys: executive_summary, key_strengths,
        skill_gaps, matched_requirements, missing_requirements,
        information_not_found, uncertain_information, interview_questions,
        evidence_source.
        """
        required_skills = self._normalize_skills(requirements.get("required_skills"))
        matched_skills = self._find_matched_skills(required_skills, self._normalize_skills(candidate.get("skills")))

        # Classify all evaluations
        eval_by_field: Dict[str, Dict[str, Any]] = {}
        for eval_result in requirement_evaluations:
            field = eval_result.get("field", "")
            if field not in eval_by_field:
                eval_by_field[field] = []
            eval_by_field[field].append(eval_result)

        # Gather per-field classifications
        skill_evals = eval_by_field.get("skills", [])
        education_eval = next(
            (e for e in eval_by_field.get("education", []) if e.get("field") == "education"), None
        )
        cgpa_eval = next(
            (e for e in eval_by_field.get("cgpa", []) if e.get("field") == "cgpa"), None
        )
        experience_eval = next(
            (e for e in eval_by_field.get("experience", []) if e.get("field") == "experience"), None
        )
        location_eval = next(
            (e for e in eval_by_field.get("location", []) if e.get("field") == "location"), None
        )

        # Collect evidence sources across all evaluations
        evidence_sources: set = set()
        for eval_result in requirement_evaluations:
            src = eval_result.get("evidence_source", "")
            if src:
                evidence_sources.add(src)
        evidence_source = (
            "both" if len(evidence_sources) > 1 else (list(evidence_sources)[0] if evidence_sources else "resume_parsing")
        )

# --- Executive summary ---
        matched_skill_names = []
        not_found_skill_names = []

        for eval_result in requirement_evaluations:
            classification = _classify_evaluation(eval_result)
            field = eval_result.get("field", "")
            req = eval_result.get("requirement", "")
            if field == "skills" and classification == "matched":
                matched_skill_names.append(str(req))
            elif field == "skills" and classification == "not_found":
                not_found_skill_names.append(str(req))

        if matched_skill_names:
            summary_parts = [f"The candidate explicitly matches {', '.join(matched_skill_names[:3])}."]
        else:
            summary_parts = ["The candidate does not explicitly match any specified requirements."]

        if not_found_skill_names:
            summary_parts.append(
                f"Key skill gaps include {', '.join(not_found_skill_names[:3])}."
            )
        if not_found_skill_names or matched_skill_names is False:
            # Check for uncertain evaluations
            uncertain_reqs = []
            for eval_result in requirement_evaluations:
                classification = _classify_evaluation(eval_result)
                if classification == "uncertain":
                    uncertain_reqs.append(eval_result)
            if uncertain_reqs:
                summary_parts.append(
                    f"Some requirements could not be reliably determined."
                )

        executive_summary = " ".join(summary_parts)

        # --- Build matched and not-found requirement lists from evaluations ---
        matched_reqs: List[tuple] = []
        not_found_reqs: List[tuple] = []
        uncertain_reqs: List[Dict[str, Any]] = []
        matched_req_names: List[str] = []
        not_found_req_names: List[str] = []

        for eval_result in requirement_evaluations:
            classification = _classify_evaluation(eval_result)
            field = eval_result.get("field", "")
            req = eval_result.get("requirement", "")
            evidence = eval_result.get("evidence", "")

            if classification == "matched":
                matched_reqs.append((str(req), str(evidence)))
                if field == "skills":
                    matched_req_names.append(str(req))
            elif classification == "not_found":
                not_found_reqs.append((str(req), str(evidence)))
                not_found_req_names.append(str(req))
            elif classification == "uncertain":
                uncertain_reqs.append(eval_result)

        # --- Key strengths (only explicitly supported strengths) ---
        key_strengths: List[str] = []
        for req, evidence in matched_reqs:
            key_strengths.append(f"{req}: {evidence}")

        # If no matched skills but candidate has some skills, mention them
        candidate_skills = self._normalize_skills(candidate.get("skills"))
        if not matched_req_names and candidate_skills:
            key_strengths.append(
                f"Candidate has skills: {', '.join(candidate_skills[:5])}"
            )

        # --- Skill gaps ( ONLY NOT_FOUND skill requirements, careful wording) ---
        skill_gaps: List[str] = []
        for req, evidence in not_found_reqs:
            if req in required_skills:
                skill_gaps.append(f"{req} was not found in the parsed resume. This does not establish that the candidate lacks {req}.")

        # --- Matched requirements ---
        matched_requirements: List[Dict[str, Any]] = []
        for req, evidence in matched_reqs:
            matched_requirements.append({"requirement": req, "evidence": evidence})

        # --- Missing requirements ---
        missing_requirements: List[Dict[str, Any]] = []
        for req, evidence in not_found_reqs:
            missing_requirements.append({"requirement": req, "evidence": evidence})

        # --- Information not found ---
        information_not_found: List[str] = []
        for req, evidence in not_found_reqs:
            information_not_found.append(f"{req} not found in resume")
        for eval_result in uncertain_reqs:
            information_not_found.append(f"{eval_result.get('requirement', '')}: information uncertain")

        # --- Uncertain information ---
        uncertain_information: List[str] = []
        for eval_result in uncertain_reqs:
            uncertain_information.append(f"{eval_result.get('requirement', '')}: {eval_result.get('evidence', '')}")

        # --- Interview questions (based ONLY on real requirements/evidence) ---
        interview_questions: List[str] = []
        for req, evidence in not_found_reqs:
            if req in required_skills:
                interview_questions.append(
                    f"Can you describe your experience with {req} and any {req} projects you have worked on?"
                )
        if not interview_questions and not_found_req_names:
            interview_questions.append(
                f"Can you tell us about your experience with {', '.join(not_found_req_names[:2])}?"
            )
        if not interview_questions:
            # Use matched skills to generate relevant questions
            for skill in matched_reqs[:2]:
                interview_questions.append(
                    f"Can you describe your experience with {skill[0]} and any {skill[0]} projects you have worked on?"
                )
        if not interview_questions:
            interview_questions.append("Can you walk us through your relevant experience?")

        # --- Score integration ---
        if score is None:
            score = self._compute_overall_score(candidate, requirements) if hasattr(self, '_compute_overall_score') else 0.0

        return {
            "executive_summary": executive_summary,
            "key_strengths": key_strengths,
            "skill_gaps": skill_gaps,
            "matched_requirements": matched_requirements,
            "missing_requirements": missing_requirements,
            "information_not_found": information_not_found,
            "uncertain_information": uncertain_information,
            "interview_questions": interview_questions,
            "evidence_source": evidence_source,
            "matching_score": score,
        }

    def _compute_overall_score(self, candidate: Dict[str, Any], requirements: Dict[str, Any]) -> float:
        """Reuse the existing V1 scoring for backward compatibility."""
        return self.match_candidate(candidate, requirements).get("score", 0.0)
