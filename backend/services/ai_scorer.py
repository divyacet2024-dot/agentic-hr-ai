"""AI scoring service that fuses semantic similarity with structured components.

Single responsibility: combine the following into a final 0-100 AI score:
- Semantic similarity (resume <-> job description embedding)
- Skills match
- Experience
- Education
- CGPA

Weights are read from the central `config.ai_scoring_config` so they can be
tuned from one file. Every component contributes a 0-100 score; missing or
unknown fields are neutralized to a configurable neutral score so the final
score is always stable and non-NaN.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from config import ai_scoring_config
from services.deterministic_scorer import DeterministicScorer, SCORE_ENGINE_VERSION


class AIScoringService:
    """Compute the final weighted AI score with a per-component breakdown."""

    def __init__(self, logger: Optional[logging.Logger] = None, weights: Optional[Dict[str, float]] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.weights = dict(weights or ai_scoring_config.weights)
        self.neutral_score = ai_scoring_config.neutral_score
        # The deterministic engine owns the number. This class only adapts its
        # output to the legacy field names that ScoreExplainer and the Excel
        # export already depend on, so there is exactly one scoring formula.
        self._engine = DeterministicScorer(
            weights=self.weights,
            neutral_score=self.neutral_score,
            eligibility_threshold=ai_scoring_config.eligibility_threshold,
        )

    def compute(self, components: Dict[str, Any]) -> Dict[str, Any]:
        """Return the final AI score and a structured breakdown.

        `components` must contain keys: semantic, skills, experience,
        education, cgpa (each a 0-100 float or None). Extra keys are ignored.

        The number comes from ``DeterministicScorer`` and never from a language
        model, so the same inputs always produce the same score.
        """
        result = self._engine.score(components)
        sanitized: Dict[str, float] = dict(result["components"])

        breakdown: Dict[str, Any] = {
            "semantic_score": sanitized["semantic"],
            "skills_score": sanitized["skills"],
            "experience_score": sanitized["experience"],
            "education_score": sanitized["education"],
            "cgpa_score": sanitized["cgpa"],
            "weights": dict(self.weights),
            "final_ai_score": result["total"],
            "component_scores": sanitized,
            # Additive fields: audit records and the explainer read these.
            "points": result["points"],
            "eligible": result["eligible"],
            "eligibility_threshold": result["eligibility_threshold"],
            "score_engine_version": SCORE_ENGINE_VERSION,
            "score_inputs_hash": result["inputs_hash"],
            "deterministic": True,
        }
        return breakdown

    def _neutralize(self, value: Any) -> float:
        """Coerce a component value to a safe 0-100 float.

        Delegates to the deterministic engine so there is exactly one coercion
        rule: None / empty / non-numeric becomes the neutral score, never zero.
        """
        return self._engine.neutralize(value)



def _isfinite(value: float) -> bool:
    import math
    return math.isfinite(value)

