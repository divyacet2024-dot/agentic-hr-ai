from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.explainer_agent import CandidateExplainerAgent
from agents.matching_agent import MatchingAgent
from memory.agent_memory import AgentMemory, AgentStatus


class EvaluationAgent:
    """AI Evaluation Council agent that combines three evaluators into a final decision."""

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        memory: Optional[AgentMemory] = None,
        workflow_id: Optional[str] = None,
        weights: Optional[Dict[str, float]] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.memory = memory
        self.workflow_id = workflow_id or "unknown"
        self.llm_agent = CandidateExplainerAgent(logger=self.logger)
        self.weights = weights or {
            "sourcer": 0.4,
            "hiring_manager": 0.4,
            "devils_advocate": 0.2,
        }

    @property
    def llm_available(self) -> bool:
        return self.llm_agent._provider != "none"

    def evaluate(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> Dict[str, Any]:
        if not candidate_data or not job_requirements:
            return {
                "executive_summary": "Evaluation could not run due to missing input.",
                "final_match_score": 0.0,
                "confidence": 0.0,
                "recommendation": "Insufficient data for evaluation.",
                "technical_strengths": [],
                "critical_missing_skills": [],
                "interview_focus": [],
                "interview_questions": [],
            }

        if not self.llm_available:
            self.logger.warning("LLM not available for EvaluationAgent; falling back to MatchingAgent.")
            return self._fallback_to_matching(candidate_data, job_requirements)

        sourcer = self._run_sourcer(candidate_data, job_requirements)
        hiring_manager = self._run_hiring_manager(candidate_data, job_requirements)
        devil = self._run_devils_advocate(candidate_data, job_requirements)

        return self._compose_decision(candidate_data, job_requirements, sourcer, hiring_manager, devil)

    def _run_sourcer(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> Dict[str, Any]:
        prompt = self._sourcer_prompt(candidate_data, job_requirements)
        result = self._run_llm_evaluator("sourcer", prompt, {
            "score": 0.0,
            "confidence": 0.0,
            "matched_skills": [],
            "missing_skills": [],
            "rationale": "Unable to parse sourcer evaluation.",
        })
        self._record_council_decision("sourcer", result)
        return result

    def _run_hiring_manager(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> Dict[str, Any]:
        prompt = self._hiring_manager_prompt(candidate_data, job_requirements)
        result = self._run_llm_evaluator("hiring_manager", prompt, {
            "score": 0.0,
            "confidence": 0.0,
            "strengths": [],
            "weaknesses": [],
            "rationale": "Unable to parse hiring manager evaluation.",
        })
        self._record_council_decision("hiring_manager", result)
        return result

    def _run_devils_advocate(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> Dict[str, Any]:
        prompt = self._devils_advocate_prompt(candidate_data, job_requirements)
        result = self._run_llm_evaluator("devils_advocate", prompt, {
            "penalty_score": 0.0,
            "confidence": 0.0,
            "red_flags": [],
            "rationale": "Unable to parse devil's advocate evaluation.",
        })
        self._record_council_decision("devils_advocate", result)
        return result

    def _run_llm_evaluator(self, evaluator_name: str, prompt: str, fallback: Dict[str, Any]) -> Dict[str, Any]:
        try:
            raw = asyncio.run(self.llm_agent._call_llm(prompt))
            data = self._parse_json(raw)
            if not isinstance(data, dict):
                raise ValueError("LLM response parsing failed")
            return {**fallback, **data}
        except Exception as exc:
            self.logger.warning("LLM evaluator %s failed: %s", evaluator_name, exc)
            return fallback

    def _parse_json(self, raw_text: str) -> Any:
        text = raw_text.strip()
        if text.startswith("```json"):
            text = text[len("```json"):]
        if text.startswith("```") and text.endswith("```"):
            text = text[3:-3].strip()
        if text.startswith("```"):
            text = text[3:].strip()
        if text.endswith("```"):
            text = text[:-3].strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    def _compose_decision(
        self,
        candidate_data: Dict[str, Any],
        job_requirements: Dict[str, Any],
        sourcer: Dict[str, Any],
        hiring_manager: Dict[str, Any],
        devil: Dict[str, Any],
    ) -> Dict[str, Any]:
        score = float(sourcer.get("score", 0.0)) * self.weights["sourcer"]
        score += float(hiring_manager.get("score", 0.0)) * self.weights["hiring_manager"]
        score -= float(devil.get("penalty_score", 0.0)) * self.weights["devils_advocate"]
        final_match_score = max(0.0, min(100.0, round(score, 2)))

        confidence_values = [
            float(sourcer.get("confidence", 0.0)),
            float(hiring_manager.get("confidence", 0.0)),
            float(devil.get("confidence", 0.0)),
        ]
        confidence = round(sum(confidence_values) / max(len(confidence_values), 1), 2)

        matched_skills = sourcer.get("matched_skills", []) or []
        strengths = hiring_manager.get("strengths", []) or []
        missing_skills = sourcer.get("missing_skills", []) or []
        red_flags = devil.get("red_flags", []) or []
        weaknesses = hiring_manager.get("weaknesses", []) or []

        recommendation = self._recommendation(final_match_score, red_flags)
        interview_focus = list({*weaknesses, *red_flags})[:5]
        interview_questions = self._build_interview_questions(missing_skills, red_flags, strengths)

        executive_summary = (
            f"The candidate demonstrates {len(matched_skills)} matched skills with a final match score of {final_match_score}. "
            f"Confidence is {confidence}. Recommendation: {recommendation}."
        )

        return {
            "executive_summary": executive_summary,
            "final_match_score": final_match_score,
            "confidence": confidence,
            "recommendation": recommendation,
            "technical_strengths": matched_skills or strengths,
            "critical_missing_skills": missing_skills,
            "interview_focus": interview_focus,
            "interview_questions": interview_questions,
            "council": {
                "sourcer": sourcer,
                "hiring_manager": hiring_manager,
                "devils_advocate": devil,
            },
        }

    def _fallback_to_matching(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> Dict[str, Any]:
        matcher = MatchingAgent(logger=self.logger)
        match_result = matcher.match_candidate(candidate_data, job_requirements)
        score = float(match_result.get("score", 0.0))
        confidence = 0.65 if match_result.get("eligible") else 0.45
        matched_skills = match_result.get("matched_skills", [])
        missing_skills = match_result.get("missing_skills", [])

        self._record_council_decision("sourcer", {
            "score": score,
            "confidence": confidence,
            "matched_skills": matched_skills,
            "missing_skills": missing_skills,
            "rationale": "Fallback evaluation provided by MatchingAgent."
        })
        self._record_council_decision("hiring_manager", {
            "score": score,
            "confidence": confidence,
            "strengths": matched_skills,
            "weaknesses": missing_skills,
            "rationale": "Fallback hiring manager reasoning based on rule-based match."
        })
        self._record_council_decision("devils_advocate", {
            "penalty_score": 100.0 - score,
            "confidence": confidence,
            "red_flags": missing_skills,
            "rationale": "Fallback devil's advocate review based on missing skills and score."
        })

        recommendation = self._recommendation(score, missing_skills)
        interview_questions = self._build_interview_questions(missing_skills, missing_skills, matched_skills)

        return {
            "executive_summary": "Fallback evaluation used rule-based matching because LLM is unavailable.",
            "final_match_score": round(score, 2),
            "confidence": round(confidence, 2),
            "recommendation": recommendation,
            "technical_strengths": matched_skills,
            "critical_missing_skills": missing_skills,
            "interview_focus": missing_skills,
            "interview_questions": interview_questions,
            "council": {
                "sourcer": {
                    "score": score,
                    "confidence": confidence,
                    "matched_skills": matched_skills,
                    "missing_skills": missing_skills,
                    "rationale": "Fallback from MatchingAgent.",
                },
                "hiring_manager": {
                    "score": score,
                    "confidence": confidence,
                    "strengths": matched_skills,
                    "weaknesses": missing_skills,
                    "rationale": "Fallback from MatchingAgent.",
                },
                "devils_advocate": {
                    "penalty_score": round(100.0 - score, 2),
                    "confidence": confidence,
                    "red_flags": missing_skills,
                    "rationale": "Fallback from MatchingAgent.",
                },
            },
        }

    def _recommendation(self, score: float, red_flags: List[str]) -> str:
        if score >= 75 and not red_flags:
            return "Strong fit — recommend interviewing."
        if score >= 55:
            return "Potential fit — recommend further review and targeted interview."
        return "Low fit — do not prioritize for hiring."

    def _build_interview_questions(self, missing_skills: List[str], red_flags: List[str], strengths: List[str]) -> List[str]:
        questions: List[str] = []
        for skill in missing_skills[:2]:
            questions.append(f"Can you describe your experience with {skill} and how you would close any gaps?")
        for flag in red_flags[:2]:
            questions.append(f"Please clarify the context around '{flag}' and how it applies to your past experience.")
        if not questions:
            questions.append("What are the most important technical challenges you have solved recently?")
        return questions[:3]

    def _record_council_decision(self, evaluator_name: str, decision: Dict[str, Any]) -> None:
        if not self.memory:
            return
        start = datetime.utcnow()
        end = datetime.utcnow()
        self.memory.record_step(
            workflow_id=self.workflow_id,
            agent_name=f"evaluation_agent.{evaluator_name}",
            status=AgentStatus.SUCCESS,
            start_time=start,
            end_time=end,
            confidence=float(decision.get("confidence", 0.0)),
            reason=str(decision.get("rationale", "")) if decision.get("rationale") else None,
            details=decision,
        )

    def _sourcer_prompt(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> str:
        return f"""
You are a sourcer evaluating a candidate profile.
Assess hard skills, required tools, and years of experience against the job requirements.
Candidate data: {json.dumps(candidate_data)}
Job requirements: {json.dumps(job_requirements)}
Respond with a JSON object containing:
- score (0-100)
- confidence (0.0-1.0)
- matched_skills (array)
- missing_skills (array)
- rationale (string)
"""

    def _hiring_manager_prompt(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> str:
        return f"""
You are a hiring manager evaluating a candidate.
Assess project quality, domain relevance, career progression, and leadership potential.
Candidate data: {json.dumps(candidate_data)}
Job requirements: {json.dumps(job_requirements)}
Respond with a JSON object containing:
- score (0-100)
- confidence (0.0-1.0)
- strengths (array)
- weaknesses (array)
- rationale (string)
"""

    def _devils_advocate_prompt(self, candidate_data: Dict[str, Any], job_requirements: Dict[str, Any]) -> str:
        return f"""
You are a devil's advocate reviewing a candidate.
Evaluate exaggerated claims, inconsistencies, missing information, and buzzwords.
Candidate data: {json.dumps(candidate_data)}
Job requirements: {json.dumps(job_requirements)}
Respond with a JSON object containing:
- penalty_score (0-100)
- confidence (0.0-1.0)
- red_flags (array)
- rationale (string)
"""
