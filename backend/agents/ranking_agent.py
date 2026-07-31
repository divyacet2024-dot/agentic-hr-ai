from __future__ import annotations

import logging
from typing import Any, Dict, List


class RankingAgent:
    """Rank matched candidates by score while handling ties and filtering ineligible entries."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def rank_candidates(self, candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Filter eligible candidates, sort by score, assign ranks, and return a ranked result."""
        if not isinstance(candidates, list):
            raise TypeError("candidates must be provided as a list.")

        try:
            eligible_candidates = [candidate for candidate in candidates if self._is_eligible(candidate)]
            sorted_candidates = sorted(
                eligible_candidates,
                key=lambda item: (-float(item.get("score", 0)), str(item.get("candidate_name", ""))),
            )

            ranked_candidates: List[Dict[str, Any]] = []
            previous_score: float | None = None
            previous_rank = 0

            for index, candidate in enumerate(sorted_candidates, start=1):
                score = float(candidate.get("score", 0))
                if previous_score is None or score != previous_score:
                    current_rank = index
                    previous_rank = current_rank
                else:
                    current_rank = previous_rank

                ranked_candidates.append(
                    {
                        "rank": current_rank,
                        "candidate_name": candidate.get("candidate_name", "Unknown"),
                        "score": round(score, 2),
                        "remarks": candidate.get("remarks", "No remarks"),
                    }
                )

                previous_score = score

            return {
                "total_candidates": len(candidates),
                "eligible_candidates": len(ranked_candidates),
                "ranked_candidates": ranked_candidates,
            }
        except Exception as exc:
            self.logger.exception("Failed to rank candidates: %s", exc)
            raise ValueError(f"Unable to rank candidates: {exc}") from exc

    def _is_eligible(self, candidate: Dict[str, Any]) -> bool:
        """Return True when the candidate is eligible for ranking."""
        if not isinstance(candidate, dict):
            return False
        return bool(candidate.get("eligible", False))
