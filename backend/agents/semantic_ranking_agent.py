"""Semantic ranking agent for the autonomous orchestrated workflow (Phase 4).

This agent wraps the shared `SemanticRankingService` so AgentOrchestrator can
run the AI ranking pipeline as a workflow step without duplicating logic. When
the feature flag ENABLE_SEMANTIC_RANKING is false, callers fall back to the
legacy MatchingAgent + RankingAgent path (handled by the orchestrator).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from config import ai_scoring_config
from services.semantic_ranking_service import SemanticRankingService


class SemanticRankingAgent:
    """Agent facade over the shared semantic ranking service."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self._service: Optional[SemanticRankingService] = None

    @property
    def enabled(self) -> bool:
        """Whether semantic ranking is enabled via the feature flag."""
        return ai_scoring_config.enable_semantic_ranking

    @property
    def service(self) -> SemanticRankingService:
        """Lazily build the shared service (avoids heavy import at startup)."""
        if self._service is None:
            self._service = SemanticRankingService(logger=self.logger)
        return self._service

    def rank(self, parsed_candidates: List[Dict[str, Any]], requirements: Dict[str, Any]) -> Dict[str, Any]:
        """Run the semantic ranking pipeline and return a ranking result dict.

        Output shape mirrors RankingAgent.rank_candidates so the workflow and
        downstream Excel/scheduler agents remain compatible:
        {
            "total_candidates": int,
            "eligible_candidates": int,
            "ranked_candidates": [...],
        }
        """
        if not isinstance(parsed_candidates, list):
            raise TypeError("parsed_candidates must be a list.")
        if not isinstance(requirements, dict):
            raise TypeError("requirements must be a dictionary.")

        ranked_candidates = self.service.rank_candidates(parsed_candidates, requirements)

        eligible = [
            candidate for candidate in ranked_candidates if candidate.get("eligible", False)
        ]
        return {
            "total_candidates": len(ranked_candidates),
            "eligible_candidates": len(eligible),
            "ranked_candidates": ranked_candidates,
        }

    def rank_legacy(self, matched_candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Delegate to the legacy RankingAgent when semantic ranking is disabled."""
        from agents.ranking_agent import RankingAgent
        return RankingAgent(logger=self.logger).rank_candidates(matched_candidates)
