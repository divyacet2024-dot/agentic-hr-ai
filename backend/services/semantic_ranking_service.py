"""Shared semantic ranking service for AI-powered resume ranking (Phase 4).

This is the SINGLE implementation used by both RecruitmentService and
AgentOrchestrator so there is no duplicated AI ranking logic.

Responsibilities:
1. Build a job-description text + per-resume text from parsed candidates.
2. Generate embeddings (API-first, TF-IDF fallback).
3. Compute semantic similarity (cosine) -> 0-100 semantic score.
4. Reuse MatchingAgent component scorers for skills/experience/education/CGPA.
5. Fuse all components via AIScoringService (weighted, configurable).
6. Produce a human-readable explanation via ScoreExplainer.
7. Preserve every legacy field (candidate_name, score, eligible, matched_skills,
   missing_skills, remarks, etc.) so existing APIs remain backward compatible.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from config import ai_scoring_config
from services.ai_scorer import AIScoringService
from services.embedding_service import build_embedding_service, EmbeddingService
from services.score_explainer import ScoreExplainer
from services.semantic_matcher import SemanticMatcher


class SemanticRankingService:
    """Semantic AI ranking pipeline shared across all entry points."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.embedding_service: EmbeddingService = build_embedding_service(logger=logger)
        self.matcher = SemanticMatcher(logger=logger)
        self.scorer = AIScoringService(logger=logger)
        self.explainer = ScoreExplainer(logger=logger)

    # ------------------------------------------------------------------ #
    # Public API                                                          #
    # ------------------------------------------------------------------ #

    def rank_candidates(
        self,
        parsed_candidates: List[Dict[str, Any]],
        requirements: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Rank parsed candidates using the semantic AI pipeline.

        Returns a list of candidate dicts preserving all legacy keys plus the
        new AI ranking fields (semantic_score, score_breakdown, explanation).
        """
        if not parsed_candidates or not isinstance(requirements, dict):
            return []

        job_text = self.build_job_description_text(requirements)
        job_vector = self._embed(job_text)

        resume_texts = [
            self.build_resume_text(candidate) for candidate in parsed_candidates
        ]
        resume_vectors = self._embed_many(resume_texts)

        from agents.matching_agent import MatchingAgent
        matcher = MatchingAgent(logger=self.logger)

        ranked: List[Dict[str, Any]] = []
        for candidate, resume_vector in zip(parsed_candidates, resume_vectors):
            semantic_score = self.matcher.match_resume_to_job(resume_vector, job_vector)

            components = matcher.score_components(candidate, requirements)
            components["semantic"] = semantic_score

            breakdown = self.scorer.compute(components)
            final_score = float(breakdown["final_ai_score"])

            match_result = matcher.match_candidate(candidate, requirements)
            matched_skills = match_result.get("matched_skills", [])
            missing_skills = match_result.get("missing_skills", [])
            eligible = match_result.get("eligible", final_score >= ai_scoring_config.eligibility_threshold)

            candidate_name = candidate.get("name") or match_result.get("candidate_name") or "Unknown"
            explanation = self.explainer.explain(breakdown, candidate_name=candidate_name)

            ranked.append({
                "candidate_name": candidate_name,
                "email": candidate.get("email"),
                "phone": candidate.get("phone"),
                "education": candidate.get("education"),
                "experience": candidate.get("experience"),
                "projects": candidate.get("projects", []),
                "raw_skills": candidate.get("skills", []),
                "matched_skills": matched_skills,
                "missing_skills": missing_skills,
                "skill_gaps": missing_skills,
                "score": round(final_score, 2),
                "eligible": bool(eligible),
                "remarks": self._generate_remarks(final_score, bool(eligible)),
                # New Phase 4 fields
                "semantic_score": round(semantic_score, 2),
                "score_breakdown": breakdown,
                "explanation": explanation,
                "ai_ranking_mode": "semantic",
            })

        ranked.sort(key=lambda item: (-float(item.get("score", 0.0)), str(item.get("candidate_name", ""))))
        return self._assign_ranks(ranked)

    # ------------------------------------------------------------------ #
    # Text builders                                                       #
    # ------------------------------------------------------------------ #

    def build_job_description_text(self, requirements: Dict[str, Any]) -> str:
        """Build a searchable text blob for the job description."""
        parts: List[str] = []
        if requirements.get("job_role"):
            parts.append(f"Job Role: {requirements['job_role']}")
        if requirements.get("required_skills"):
            parts.append("Required Skills: " + ", ".join(requirements["required_skills"]))
        if requirements.get("education"):
            parts.append(f"Education: {requirements['education']}")
        if requirements.get("experience"):
            parts.append(f"Experience: {requirements['experience']}")
        if requirements.get("location"):
            parts.append(f"Location: {requirements['location']}")
        if requirements.get("minimum_cgpa") is not None:
            parts.append(f"Minimum CGPA: {requirements['minimum_cgpa']}")
        return "\n".join(parts)

    def build_resume_text(self, candidate: Dict[str, Any]) -> str:
        """Build a searchable text blob from a parsed candidate."""
        parts: List[str] = []
        if candidate.get("skills"):
            parts.append("Skills: " + ", ".join(str(s) for s in candidate["skills"]))
        if candidate.get("education"):
            education = candidate.get("education")
            parts.append("Education: " + self._join(education))
        if candidate.get("experience"):
            parts.append("Experience: " + self._join(candidate["experience"]))
        if candidate.get("projects"):
            parts.append("Projects: " + self._join(candidate["projects"]))
        if candidate.get("cgpa") is not None:
            parts.append(f"CGPA: {candidate['cgpa']}")
        if candidate.get("location"):
            parts.append(f"Location: {candidate['location']}")
        # Include the raw name only when present; it adds negligible semantic
        # value and avoids reinforcing PII in embeddings when not needed.
        return "\n".join(parts)

    # ------------------------------------------------------------------ #
    # Internal helpers                                                    #
    # ------------------------------------------------------------------ #

    def _embed(self, text: str) -> List[float]:
        try:
            return self.embedding_service.embed(text)
        except Exception as exc:
            self.logger.warning("Embedding failed, using TF-IDF fallback: %s", exc)
            try:
                from services.embedding_service import TfidfEmbeddingService
                return TfidfEmbeddingService(logger=self.logger).embed(text)
            except Exception:
                return [0.0] * 384

    def _embed_many(self, texts: List[str]) -> List[List[float]]:
        try:
            return self.embedding_service.embed_many(texts)
        except Exception as exc:
            self.logger.warning("Batch embedding failed, using TF-IDF fallback: %s", exc)
            try:
                from services.embedding_service import TfidfEmbeddingService
                return TfidfEmbeddingService(logger=self.logger).embed_many(texts)
            except Exception:
                return [[0.0] * 384 for _ in texts]

    def _join(self, value: Any) -> str:
        if isinstance(value, list):
            return "; ".join(str(item) for item in value if item is not None)
        return str(value) if value is not None else ""

    def _assign_ranks(self, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Assign dense/competition ranks (ties share the same rank)."""
        previous_score: Optional[float] = None
        previous_rank = 0
        for index, candidate in enumerate(candidates, start=1):
            score = float(candidate.get("score", 0.0))
            if previous_score is None or score != previous_score:
                current_rank = index
                previous_rank = current_rank
            else:
                current_rank = previous_rank
            candidate["rank"] = current_rank
            previous_score = score
        return candidates

    def _generate_remarks(self, score: float, eligible: bool) -> str:
        if eligible and score >= 80:
            return "Excellent Ai match"
        if eligible and score >= 60:
            return "Good AI match"
        if eligible:
            return "Fair AI match"
        return "Needs improvement"
