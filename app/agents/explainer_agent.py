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

        # Attempt providers in preferred order with retries
        providers = []
        if self._provider == "gemini":
            providers = ["gemini", "openai"]
        elif self._provider == "openai":
            providers = ["openai", "gemini"]
        else:
            providers = ["openai", "gemini"]

        last_exc = None
        for provider in providers:
            for attempt in range(2):
                try:
                    self.logger.info("Explainer: invoking provider=%s attempt=%s prompt_size=%s", provider, attempt + 1, len(prompt))
                    if provider == "gemini":
                        raw = await asyncio.wait_for(self._call_gemini(prompt), timeout=self.timeout)
                    else:
                        raw = await asyncio.wait_for(self._call_openai(prompt), timeout=self.timeout)

                    parsed = self._parse_response(raw, candidate_data, job_requirements)
                    if parsed:
                        parsed.setdefault("_meta", {})["provider"] = provider
                        return parsed
                except (asyncio.TimeoutError, RuntimeError, ValueError, Exception) as exc:
                    last_exc = exc
                    self.logger.warning("Explainer: provider=%s attempt=%s failed: %s", provider, attempt + 1, exc)
                    await asyncio.sleep(0.5)

        # If all providers failed, return structured local explanation
        self.logger.warning("Explainer: all providers failed, returning local structured explanation: %s", last_exc)
        return self._fallback_structured_response(candidate_data, job_requirements)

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
- match_score: numeric value between 0 and 100.
- why_selected: array of strings explaining why this candidate was selected.
- why_deducted: array of strings explaining why points were deducted.
- technical_strengths: array of strings listing the top technical strengths.
- weaknesses: array of strings listing the candidate's weaknesses.
- missing_skills: array of strings listing missing or weak required skills.
- hiring_recommendation: string with a short hiring recommendation.
- confidence_score: numeric value between 0 and 1.
- interview_questions: array of 3 strings containing tailored technical or behavioral interview questions.
- final_decision: string containing the final decision (shortlist, consider, reject).

Additionally, include legacy keys for compatibility if possible:
- key_strengths
- skill_gaps

Rules:
- Be concise and specific.
- Use the candidate's resume claims and the job requirements.
- If uncertain, mention realistic gaps and ask practical questions.
- Return valid JSON only, with all required keys present.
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
        model = os.getenv("GEMINI_MODEL", "gemini-1.5-mini")
        start = __import__("time").perf_counter()

        try:
            import google.genai as genai
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("google.genai is not installed") from exc

        try:
            text = ""
            # Preferred modern client interface
            if hasattr(genai, "Client"):
                client = genai.Client()
                if hasattr(client, "responses"):
                    resp = client.responses.create(model=model, input=prompt)
                    text = getattr(resp, "output_text", None) or getattr(resp, "text", None) or str(resp)
                elif hasattr(client, "generate_text"):
                    resp = client.generate_text(model=model, prompt=prompt)
                    text = getattr(resp, "text", None) or str(resp)

            # Fallback interfaces
            if not text and hasattr(genai, "generate_text"):
                try:
                    resp = genai.generate_text(model=model, prompt=prompt)
                    text = getattr(resp, "text", None) or str(resp)
                except Exception:
                    text = ""

            if not text and hasattr(genai, "TextGeneration"):
                try:
                    tg = genai.TextGeneration()
                    resp = tg.generate(model=model, prompt=prompt)
                    text = getattr(resp, "text", None) or str(resp)
                except Exception:
                    text = ""

            elapsed = __import__("time").perf_counter() - start
            self.logger.info("Explainer: Gemini call finished; model=%s prompt_size=%s response_time=%.3fs", model, len(prompt), elapsed)

            if not text:
                raise RuntimeError("Gemini returned empty response")
            return text
        except Exception as exc:
            elapsed = __import__("time").perf_counter() - start
            self.logger.warning("Explainer: Gemini provider error model=%s error=%s response_time=%.3fs", model, exc, elapsed)
            raise

    async def _call_openai(self, prompt: str) -> str:
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set")
        if openai is None:
            raise RuntimeError("openai package is not installed")
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        start = __import__("time").perf_counter()
        client = openai.AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        try:
            self.logger.info("Explainer: OpenAI call started; model=%s prompt_size=%s", model, len(prompt))
            response = await client.responses.create(
                model=model,
                input=prompt,
                temperature=0.2,
            )
            elapsed = __import__("time").perf_counter() - start
            self.logger.info("Explainer: OpenAI call finished; model=%s response_time=%.3fs", model, elapsed)
            return getattr(response, "output_text", getattr(response, "text", ""))
        except Exception as exc:
            elapsed = __import__("time").perf_counter() - start
            self.logger.warning("Explainer: OpenAI provider error model=%s error=%s response_time=%.3fs", model, exc, elapsed)
            raise

    def _parse_response(self, response: str, candidate_data: dict, job_requirements: dict) -> Optional[dict]:
        if not response:
            return None

        text = response.strip()
        if text.startswith("```json"):
            text = text[len("```json"):]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]

        text = text.strip()

        payload = None
        try:
            payload = json.loads(text)
        except Exception:
            payload = None

        if isinstance(payload, dict):
            return self._coerce_explanation_payload(payload)

        # try to extract json blob inside text
        try:
            s = text.find("{")
            e = text.rfind("}")
            if s != -1 and e != -1 and e > s:
                maybe = text[s:e+1]
                payload = json.loads(maybe)
                if isinstance(payload, dict):
                    return self._coerce_explanation_payload(payload)
        except Exception:
            pass

        return self._fallback_structured_response(candidate_data, job_requirements)

    def _coerce_explanation_payload(self, payload: dict) -> dict:
        explanation = {
            "executive_summary": self._coerce_string(payload.get("executive_summary")) or "No executive summary provided.",
            "match_score": float(payload.get("match_score", payload.get("score", 0.0))) if payload.get("match_score") is not None or payload.get("score") is not None else 0.0,
            "why_selected": self._coerce_list(payload.get("why_selected") or payload.get("why_the_candidate_was_selected"), 1),
            "why_deducted": self._coerce_list(payload.get("why_deducted") or payload.get("deductions"), 0),
            "technical_strengths": self._coerce_list(payload.get("technical_strengths") or payload.get("key_strengths"), 0),
            "weaknesses": self._coerce_list(payload.get("weaknesses"), 0),
            "missing_skills": self._coerce_list(payload.get("missing_skills") or payload.get("skill_gaps"), 0),
            "hiring_recommendation": self._coerce_string(payload.get("hiring_recommendation") or payload.get("recommendation")) or "Needs review",
            "confidence_score": float(payload.get("confidence_score", payload.get("confidence", 0.0))) if payload.get("confidence_score") is not None or payload.get("confidence") is not None else 0.0,
            "interview_questions": self._coerce_list(payload.get("interview_questions"), 3),
            "final_decision": self._coerce_string(payload.get("final_decision") or payload.get("decision")) or "undecided",
        }

        # Preserve legacy dashboard-compatible fields
        explanation["key_strengths"] = explanation["technical_strengths"]
        explanation["skill_gaps"] = explanation["missing_skills"]
        return explanation

    def _fallback_structured_response(self, candidate_data: dict, job_requirements: dict) -> dict:
        candidate_name = candidate_data.get("name") or "The candidate"
        required_skills = [s.lower() for s in (job_requirements.get("required_skills") or [])]
        skills = [s.lower() for s in (candidate_data.get("skills") or [])]
        matched = [s for s in required_skills if any(s in ks for ks in skills)]
        missing = [s for s in required_skills if s not in matched]
        score = round(min(100.0, max(0.0, (len(matched) / max(1, len(required_skills))) * 100.0)), 2) if required_skills else 0.0

        return {
            "executive_summary": f"{candidate_name} matches {len(matched)}/{len(required_skills)} required skills.",
            "match_score": score,
            "why_selected": matched[:3] or ["Relevant experience"],
            "why_deducted": missing[:3] or ["Missing role-specific skills"],
            "technical_strengths": matched[:5],
            "key_strengths": matched[:5],
            "weaknesses": missing[:3],
            "missing_skills": missing,
            "skill_gaps": missing,
            "hiring_recommendation": "consider" if score >= 50 else "reject",
            "confidence_score": round(0.6 + min(0.4, score / 100.0), 2),
            "interview_questions": [f"Please describe your experience with {s}." for s in (matched[:2] or ["the core requirements"])],
            "final_decision": "shortlist" if score >= 75 else ("consider" if score >= 50 else "reject"),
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
