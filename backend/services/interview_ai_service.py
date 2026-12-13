"""Stateless AI capabilities used by the persistent interview workflow."""
from __future__ import annotations

from typing import Any

from services.evaluation_agent import EvaluationAgent
from services.interview_question_generator import InterviewQuestionGenerator


class InterviewAIService:
    """Generates and evaluates interview content without owning interview state."""

    def __init__(
        self,
        *,
        question_generator: InterviewQuestionGenerator | None = None,
        evaluator: EvaluationAgent | None = None,
    ) -> None:
        self.question_generator = question_generator or InterviewQuestionGenerator()
        self.evaluator = evaluator or EvaluationAgent()

    def generate_questions(
        self,
        *,
        job_role: str,
        required_skills: list[str],
        minimum_experience_years: float | None,
        candidate_skills: list[str],
        candidate_projects: list[str],
        candidate_experience: list[str],
        question_count: int,
    ) -> list[dict[str, Any]]:
        return self.question_generator.generate(
            job_role=job_role,
            required_skills=required_skills,
            minimum_experience_years=minimum_experience_years,
            candidate_skills=candidate_skills,
            candidate_projects=candidate_projects,
            candidate_experience=candidate_experience,
            question_count=question_count,
        )

    def evaluate_answers(
        self,
        *,
        questions: list[dict[str, Any]],
        answers: list[dict[str, Any]],
        required_skills: list[str],
        candidate_skills: list[str],
        job_role: str,
    ) -> dict[str, Any]:
        report = self.evaluator.evaluate(
            {
                "questions": questions,
                "answers": answers,
                "resume_skills": candidate_skills,
            },
            {"job_role": job_role, "required_skills": required_skills},
        )
        report["human_review_required"] = True
        report["recommendation_status"] = "pending_human_review"
        return report
