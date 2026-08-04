"""Score explainer service.

Single responsibility: convert an AI score breakdown into a human-readable,
per-component explanation so every candidate's score is transparent and
auditable (requirement #6 of Phase 4).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional


class ScoreExplainer:
    """Generate a structured, human-readable explanation for an AI score."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def explain(self, breakdown: Dict[str, Any], candidate_name: str = "The candidate") -> Dict[str, Any]:
        """Return an explanation dict derived from the scoring breakdown.

        `breakdown` is the output of AIScoringService.compute().
        """
        final_score = float(breakdown.get("final_ai_score", 0.0))
        semantic = float(breakdown.get("semantic_score", 0.0))
        skills = float(breakdown.get("skills_score", 0.0))
        experience = float(breakdown.get("experience_score", 0.0))
        education = float(breakdown.get("education_score", 0.0))
        cgpa = float(breakdown.get("cgpa_score", 0.0))
        weights = breakdown.get("weights", {})

        reasons_for = self._build_reasons_for(
            semantic=semantic,
            skills=skills,
            experience=experience,
            education=education,
            cgpa=cgpa,
        )
        reasons_against = self._build_reasons_against(
            semantic=semantic,
            skills=skills,
            experience=experience,
            education=education,
            cgpa=cgpa,
        )

        executive_summary = (
            f"{candidate_name} received an AI score of {final_score:.1f}/100, "
            f"combining semantic fit ({semantic:.1f}), skills match ({skills:.1f}), "
            f"experience ({experience:.1f}), education ({education:.1f}), and "
            f"CGPA ({cgpa:.1f})."
        )

        if final_score >= 75:
            recommendation = "Strong fit — recommend shortlisting."
        elif final_score >= 50:
            recommendation = "Potential fit — recommend further review."
        else:
            recommendation = "Low fit — not prioritized for shortlisting."

        return {
            "executive_summary": executive_summary,
            "why_selected": reasons_for,
            "why_deducted": reasons_against,
            "score_breakdown": {
                "semantic": semantic,
                "skills": skills,
                "experience": experience,
                "education": education,
                "cgpa": cgpa,
                "weights": weights,
            },
            "final_ai_score": final_score,
            "hiring_recommendation": recommendation,
            "match_score": final_score,
        }

    def _build_reasons_for(
        self,
        semantic: float,
        skills: float,
        experience: float,
        education: float,
        cgpa: float,
    ) -> List[str]:
        reasons: List[str] = []
        if semantic >= 60:
            reasons.append(f"Semantic similarity between the resume and job description is strong ({semantic:.1f}/100).")
        if skills >= 60:
            reasons.append(f"Required skills overlap is solid ({skills:.1f}/100).")
        if experience >= 60:
            reasons.append(f"Relevant experience aligns well with the role ({experience:.1f}/100).")
        if education >= 60:
            reasons.append(f"Education level matches the requirement ({education:.1f}/100).")
        if cgpa >= 60:
            reasons.append(f"CGPA meets the minimum requirement ({cgpa:.1f}/100).")
        if not reasons:
            reasons.append("The candidate meets the core role requirements at a baseline level.")
        return reasons

    def _build_reasons_against(
        self,
        semantic: float,
        skills: float,
        experience: float,
        education: float,
        cgpa: float,
    ) -> List[str]:
        reasons: List[str] = []
        if semantic < 50:
            reasons.append(f"Semantic similarity is below average ({semantic:.1f}/100).")
        if skills < 50:
            reasons.append(f"Coverage of required skills is limited ({skills:.1f}/100).")
        if experience < 50:
            reasons.append(f"Experience alignment is weaker ({experience:.1f}/100).")
        if education < 50:
            reasons.append(f"Education does not fully match the requirement ({education:.1f}/100).")
        if cgpa < 50:
            reasons.append(f"CGPA is below the expected threshold ({cgpa:.1f}/100).")
        if not reasons:
            reasons.append("No major deductions were identified in this screening.")
        return reasons
