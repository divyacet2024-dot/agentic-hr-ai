from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Dict, List, Optional

try:
    import openai
except Exception:  # pragma: no cover
    openai = None


class CandidateExplainerAgent:
    """Generate structured candidate explanations using an LLM with retries and fallback formatting."""

    def __init__(self, logger: Optional[logging.Logger] = None, timeout: float = 20.0) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.timeout = timeout
        self._provider = self._detect_provider()

    def _detect_provider(self) -> str:
        if os.getenv("GEMINI_API_KEY"):
            return "gemini"
        if os.getenv("OPENAI_API_KEY"):
            return "openai"
        return "none"

    async def explain_candidate(self, candidate_data: dict, job_requirements: dict) -> dict:
        """Create a structured explanation for a candidate against a job specification."""
        if not isinstance(candidate_data, dict):
            raise TypeError("candidate_data must be a dictionary")
        if not isinstance(job_requirements, dict):
            raise TypeError("job_requirements must be a dictionary")

        prompt = self._build_prompt(candidate_data, job_requirements)

        for attempt in range(3):
            try:
                response = await asyncio.wait_for(self._call_llm(prompt), timeout=self.timeout)
                parsed = self._parse_response(response)
                if parsed:
                    return parsed
            except (asyncio.TimeoutError, RuntimeError, ValueError) as exc:
                self.logger.warning("Candidate explainer attempt %s failed: %s", attempt + 1, exc)
                if attempt == 2:
                    break
                await asyncio.sleep(1)

        return self._fallback_response(candidate_data, job_requirements)

    def _build_prompt(self, candidate_data: dict, job_requirements: dict) -> str:
        return f"""
You are an expert HR and technical recruiter.
Analyze the candidate and produce structured JSON only.
Candidate data:
{json.dumps(candidate_data, indent=2)}

Job requirements:
{json.dumps(job_requirements, indent=2)}

Return a JSON object with exactly these keys:
- executive_summary: 2-3 sentences summarizing why the candidate is shortlisted.
- key_strengths: array of 3 strings listing the top matching qualifications or projects.
- skill_gaps: array of missing or weak areas relative to the job spec.
- interview_questions: array of 3 strings containing tailored technical or behavioral interview questions.

Rules:
- Be concise and specific.
- Use the candidate's resume claims and the job requirements.
- If uncertain, mention realistic gaps and ask practical questions.
"""

    async def _call_llm(self, prompt: str) -> str:
        if self._provider == "gemini":
            return await self._call_gemini(prompt)
        if self._provider == "openai":
            return await self._call_openai(prompt)
        raise RuntimeError("No LLM API key configured. Please set GEMINI_API_KEY or OPENAI_API_KEY.")

    async def _call_gemini(self, prompt: str) -> str:
        if not os.getenv("GEMINI_API_KEY"):
            raise RuntimeError("GEMINI_API_KEY is not set")

        try:
            import google.generativeai as genai
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("google-generativeai is not installed") from exc

        genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
        model = genai.GenerativeModel("gemini-1.5-flash")
        response = model.generate_content(prompt)
        return getattr(response, "text", "")

    async def _call_openai(self, prompt: str) -> str:
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set")
        if openai is None:
            raise RuntimeError("openai package is not installed")

        client = openai.AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        response = await client.responses.create(
            model="gpt-4o-mini",
            input=prompt,
            temperature=0.2,
        )
        return response.output_text

    def _parse_response(self, response: str) -> Optional[dict]:
        if not response:
            return None

        text = response.strip()
        if text.startswith("```json"):
            text = text[len("```json"):]
        if text.startswith("```"):
            text = text[:-3].strip() if text.endswith("```") else text.strip()
        if text.endswith("```"):
            text = text[:-3].strip()

        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return None

        if not isinstance(payload, dict):
            return None

        return {
            "executive_summary": self._coerce_string(payload.get("executive_summary")) or "Candidate appears to be a strong fit for the role.",
            "key_strengths": self._coerce_list(payload.get("key_strengths"), 3),
            "skill_gaps": self._coerce_list(payload.get("skill_gaps"), 0),
            "interview_questions": self._coerce_list(payload.get("interview_questions"), 3),
        }

    def _fallback_response(self, candidate_data: dict, job_requirements: dict) -> dict:
        candidate_name = candidate_data.get("name") or "the candidate"
        required_skills = job_requirements.get("required_skills") or []
        skills = candidate_data.get("skills") or []
        matched_skills = [skill for skill in required_skills if any(skill.lower() in str(candidate_skill).lower() for candidate_skill in skills)]
        missing_skills = [skill for skill in required_skills if skill not in matched_skills]

        return {
            "executive_summary": f"{candidate_name} appears to be a reasonable fit for the role based on available resume information and the job requirements.",
            "key_strengths": matched_skills[:3] or ["Relevant experience and resume alignment"],
            "skill_gaps": missing_skills[:3] or ["Further validation of role-specific depth may be needed"],
            "interview_questions": [
                f"Can you walk us through your experience with {', '.join(matched_skills[:2] or ['the core role requirements'])}?",
                "How have you applied your experience to deliver measurable outcomes in prior roles?",
                "What additional skills would you need to ramp up quickly for this position?",
            ],
        }

    def _coerce_string(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str):
            return value.strip() or None
        return str(value)

    def _coerce_list(self, value: Any, minimum: int) -> List[str]:
        if not isinstance(value, list):
            return [] if minimum == 0 else ["Needs additional validation"]
        cleaned = [self._coerce_string(item) for item in value if self._coerce_string(item)]
        if minimum and len(cleaned) < minimum:
            return cleaned + ["Needs additional validation"] * (minimum - len(cleaned))
        return cleaned
