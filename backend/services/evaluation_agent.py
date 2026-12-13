"""Interview evaluation agent with rubric-based scoring."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class EvaluationAgent:
    """Evaluates interview answers using a rubric with quoted evidence."""

    RUBRIC_CATEGORIES = ["technical_skills", "problem_solving", "communication", "experience_fit"]

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def evaluate(self, interview_data: Dict[str, Any], job_data: Dict[str, Any]) -> Dict[str, Any]:
        """Evaluate an interview and produce a scored report.

        Uses anonymized data only (no name, gender, photo, age).
        """
        answers = interview_data.get("answers", [])
        questions = interview_data.get("questions", [])
        required_skills = job_data.get("required_skills", [])

        # Build evidence quotes from answers
        evidence = self._extract_evidence(answers)

        # Score each category 0-10
        scores = {}
        for category in self.RUBRIC_CATEGORIES:
            score, quote = self._score_category(category, answers, required_skills)
            scores[category] = {
                "score": score,
                "evidence_quote": quote,
            }

        # Overall score
        overall = sum(s["score"] for s in scores.values()) / len(scores)

        # Resume vs interview consistency check
        inconsistencies = self._check_consistency(interview_data, job_data)

        # Determine recommendation
        recommendation = self._recommendation(overall)
        confidence = self._confidence(answers, scores)

        # Summary
        strengths = self._strengths(scores, answers)
        concerns = self._concerns(scores, inconsistencies)

        return {
            "scores": scores,
            "overall_score": round(overall, 1),
            "evidence": evidence,
            "inconsistencies": inconsistencies,
            "strengths": strengths,
            "concerns": concerns,
            "recommendation": recommendation,
            "confidence": confidence,
            "anonymized": True,
        }

    def _extract_evidence(self, answers: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """Extract quoted evidence from candidate answers."""
        evidence = []
        for ans in answers:
            text = ans.get("answer", "")
            if text:
                # Quote first 100 chars as evidence
                quote = text[:100].strip()
                if len(text) > 100:
                    quote += "..."
                evidence.append({
                    "question_id": ans.get("question_id", ""),
                    "quote": quote,
                })
        return evidence

    def _score_category(self, category: str, answers: List[Dict[str, Any]], required_skills: List[str]) -> tuple:
        """Score a single category 0-10 with evidence quote."""
        if not answers:
            return 0, "No answers provided"

        # Simple heuristic scoring based on answer length and content
        total_words = sum(len(a.get("answer", "").split()) for a in answers)
        avg_words = total_words / len(answers) if answers else 0

        # Find best evidence quote
        best_quote = ""
        best_score = 0

        for ans in answers:
            text = ans.get("answer", "").lower()
            score = 0
            if category == "technical_skills":
                skill_matches = sum(1 for skill in required_skills if skill.lower() in text)
                score = min(10, skill_matches * 2 + (2 if avg_words > 30 else 0))
            elif category == "problem_solving":
                if any(w in text for w in ["approach", "step", "first", "then", "debug", "analyze"]):
                    score = min(10, 5 + (2 if avg_words > 40 else 0))
                else:
                    score = 3
            elif category == "communication":
                if avg_words > 50:
                    score = min(10, 6 + (avg_words // 50))
                else:
                    score = min(10, max(3, avg_words // 10))
            elif category == "experience_fit":
                if any(w in text for w in ["experience", "project", "worked", "built", "developed"]):
                    score = min(10, 5 + (2 if avg_words > 30 else 0))
                else:
                    score = 3

            if score > best_score:
                best_score = score
                best_quote = ans.get("answer", "")[:120].strip()

        if not best_quote:
            best_quote = "No relevant evidence found"

        return min(10, max(0, best_score)), best_quote

    def _check_consistency(self, interview_data: Dict[str, Any], job_data: Dict[str, Any]) -> List[Dict[str, str]]:
        """Compare resume claims vs interview answers."""
        inconsistencies = []
        resume_skills = interview_data.get("resume_skills", [])
        answers_text = " ".join(a.get("answer", "") for a in interview_data.get("answers", [])).lower()

        for skill in resume_skills:
            if skill.lower() not in answers_text:
                inconsistencies.append({
                    "claim": skill,
                    "issue": "Claimed on resume but not mentioned in interview answers",
                    "severity": "low",
                })

        return inconsistencies

    def _recommendation(self, overall: float) -> str:
        if overall >= 8.0:
            return "Strong Yes"
        elif overall >= 6.5:
            return "Yes"
        elif overall >= 4.5:
            return "Maybe"
        else:
            return "No"

    def _confidence(self, answers: List[Dict[str, Any]], scores: Dict[str, Any]) -> str:
        if len(answers) < 3:
            return "low"
        avg_score = sum(s["score"] for s in scores.values()) / len(scores)
        if avg_score > 7 and len(answers) >= 6:
            return "high"
        elif avg_score > 4:
            return "medium"
        return "low"

    def _strengths(self, scores: Dict[str, Any], answers: List[Dict[str, Any]]) -> List[str]:
        strengths = []
        for cat, data in scores.items():
            if data["score"] >= 7:
                strengths.append(f"Strong {cat.replace('_', ' ')} (score: {data['score']}/10)")
        if not strengths:
            strengths.append("Candidate completed the interview")
        return strengths

    def _concerns(self, scores: Dict[str, Any], inconsistencies: List[Dict[str, str]]) -> List[str]:
        concerns = []
        for cat, data in scores.items():
            if data["score"] < 5:
                concerns.append(f"Low {cat.replace('_', ' ')} (score: {data['score']}/10)")
        for inc in inconsistencies:
            concerns.append(f"Inconsistency: {inc['claim']} — {inc['issue']}")
        if not concerns:
            concerns.append("No major concerns identified")
        return concerns

    def explain_score(self, category: str, evaluation: Dict[str, Any]) -> Dict[str, Any]:
        """Explain a specific score with evidence."""
        score_data = evaluation.get("scores", {}).get(category, {})
        return {
            "category": category,
            "score": score_data.get("score", 0),
            "evidence_quote": score_data.get("evidence_quote", ""),
            "explanation": f"The score of {score_data.get('score', 0)}/10 for {category.replace('_', ' ')} "
                           f"is based on the quoted evidence from the candidate's answers.",
        }
