"""Job- and resume-grounded question generation for first-round interviews."""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Protocol


class InterviewLLM(Protocol):
    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]: ...


PYTHON_QUESTIONS = [
    "What is the difference between a list and a tuple in Python, and when would you use each?",
    "How do you handle exceptions in Python? Give a simple example.",
    "What is the difference between a class method, static method, and instance method?",
    "How would you find and improve a slow Python function?",
    "What is a Python generator, and when is it useful?",
]
logger = logging.getLogger(__name__)


class InterviewQuestionGenerator:
    def __init__(self, client: InterviewLLM | None = None) -> None:
        self.client = client

    def generate(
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
        if not 3 <= question_count <= 12:
            raise ValueError("question_count must be between 3 and 12")

        evidence = [item.strip() for item in [*candidate_projects, *candidate_experience] if item.strip()]
        candidate_context = {
            "skills": candidate_skills,
            "projects_and_experience": evidence,
        }
        if self.client is not None and required_skills:
            try:
                generated = self._generate_with_llm(
                    job_role, required_skills, minimum_experience_years,
                    candidate_context, question_count,
                )
                if generated is not None:
                    return generated
            except Exception:
                logger.warning("Interview question generation failed; using the static question bank.")
                pass

        return self._fallback(
            job_role, required_skills, evidence, minimum_experience_years, question_count
        )

    def _generate_with_llm(
        self,
        job_role: str,
        skills: list[str],
        experience_years: float | None,
        candidate_context: dict[str, list[str]],
        question_count: int,
    ) -> list[dict[str, Any]] | None:
        prompt = {
            "job_role": job_role,
            "required_skills": skills,
            "minimum_experience_years": experience_years,
            "candidate_evidence": candidate_context,
            "question_count": question_count,
            "rules": [
                f"Return exactly {question_count} questions as JSON array.",
                f"Use {question_count - 1} skill/fundamentals questions and one resume-specific experience question.",
                "Cover the highest-priority required skills, without asking duplicate questions.",
                "The experience question must refer to an actual project or experience claim when available.",
                "Ask one concise question at a time; responses should take 2-4 sentences and at most 3 minutes.",
                "Use only job-relevant evidence. Do not infer or evaluate protected characteristics.",
                "Each object must contain category, skill, question, and difficulty.",
            ],
        }
        response = self.client.complete(
            [
                {
                    "role": "system",
                    "content": "Create structured, fair first-round interview questions. Return only valid JSON.",
                },
                {"role": "user", "content": json.dumps(prompt)},
            ],
            [],
        )
        content = str(response.get("content", "")).strip()
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE)
        try:
            items = json.loads(content)
        except json.JSONDecodeError:
            return None
        if not isinstance(items, list) or len(items) != question_count:
            return None

        normalized: list[dict[str, Any]] = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                return None
            question = item.get("question")
            category = item.get("category")
            if not isinstance(question, str) or not question.strip():
                return None
            expected_category = "experience" if index == question_count - 1 else "skill"
            normalized.append(
                self._question(
                    index,
                    question.strip(),
                    expected_category,
                    str(item.get("skill") or "").strip(),
                    self._difficulty(item.get("difficulty")),
                )
            )

        skill_questions = normalized[:-1]
        if not skill_questions:
            return None
        covered = " ".join(
            f"{item['skill']} {item['question']}" for item in skill_questions
        ).casefold()
        top_skills = skills[: min(5, len(skills), question_count - 1)]
        if any(skill.casefold() not in covered for skill in top_skills):
            return None
        if not candidate_context["projects_and_experience"]:
            normalized[-1]["question"] = (
                f"Tell us about one project relevant to the {job_role} role, what you contributed, "
                "and one challenge you solved."
            )
        return normalized

    @staticmethod
    def _fallback(
        job_role: str,
        skills: list[str],
        evidence: list[str],
        experience_years: float | None,
        question_count: int,
    ) -> list[dict[str, Any]]:
        difficulty = InterviewQuestionGenerator._difficulty_from_years(experience_years)
        skill_count = question_count - 1
        normalized_skills = [skill.strip() for skill in skills if skill.strip()]
        if not normalized_skills and "python" in job_role.casefold():
            normalized_skills = ["Python"]
        questions: list[dict[str, Any]] = []

        if normalized_skills:
            python_index = 0
            skill_questions = []
            for index in range(skill_count):
                skill = normalized_skills[index % len(normalized_skills)]
                if "python" in skill.casefold() and python_index < len(PYTHON_QUESTIONS):
                    skill_questions.append(PYTHON_QUESTIONS[python_index])
                    python_index += 1
                else:
                    skill_questions.append(InterviewQuestionGenerator._skill_template(skill))
        else:
            skill_questions = [
                f"What core concept or tool do you use most in {job_role}, and how have you applied it?",
                f"How do you test the quality of your work as a {job_role}?",
                f"Describe how you would investigate a problem in a typical {job_role} task.",
            ][:skill_count]

        for index, text in enumerate(skill_questions[:skill_count]):
            skill = normalized_skills[index % len(normalized_skills)] if normalized_skills else job_role
            questions.append(
                InterviewQuestionGenerator._question(index, text, "skill", skill, difficulty)
            )

        evidence_hint = evidence[0] if evidence else ""
        experience_question = (
            f"In your resume you mention “{evidence_hint[:180]}”. What was your specific contribution "
            "and what result did you achieve?"
            if evidence_hint
            else f"Tell us about one project relevant to the {job_role} role, what you contributed, and one challenge you solved."
        )
        questions.append(
            InterviewQuestionGenerator._question(
                len(questions), experience_question, "experience", "", difficulty
            )
        )
        return questions

    @staticmethod
    def _skill_template(skill: str) -> str:
        common = {
            "react": "How do you decide between local component state and shared state in React?",
            "sql": "How would you use an index to improve a slow SQL query, and what trade-off does it introduce?",
            "java": "How do interfaces and classes differ in Java, and when would you use each?",
            "javascript": "How do promises and async/await help manage asynchronous JavaScript?",
        }
        for key, question in common.items():
            if key in skill.casefold():
                return question
        return f"Explain a core concept in {skill} and describe when you would use it in a real project."

    @staticmethod
    def _difficulty_from_years(value: float | None) -> str:
        if value is None or value < 2:
            return "beginner"
        if value < 5:
            return "intermediate"
        return "advanced"

    @staticmethod
    def _difficulty(value: Any) -> str:
        cleaned = str(value or "").casefold()
        return cleaned if cleaned in {"beginner", "intermediate", "advanced"} else "beginner"

    @staticmethod
    def _question(index: int, text: str, category: str, skill: str, difficulty: str) -> dict[str, Any]:
        return {
            "question_id": f"q{index + 1}",
            "category": category,
            "skill": skill,
            "question": text,
            "difficulty": difficulty,
            "time_limit_seconds": 180,
        }
