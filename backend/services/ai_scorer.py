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


class AIScoringService:
    """Compute the final weighted AI score with a per-component breakdown."""

    def __init__(self, logger: Optional[logging.Logger] = None, weights: Optional[Dict[str, float]] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.weights = dict(weights or ai_scoring_config.weights)
        self.neutral_score = ai_scoring_config.neutral_score

    def compute(self, components: Dict[str, Any]) -> Dict[str, Any]:
        """Return the final AI score and a structured breakdown.

        `components` must contain keys: semantic, skills, experience,
        education, cgpa (each a 0-100 float or None). Extra keys are ignored.
        """
        sanitized: Dict[str, float] = {}
        for name, weight in self.weights.items():
            raw = components.get(name)
            sanitized[name] = self._neutralize(raw)

        weighted_sum = 0.0
        weight_total = 0.0
        for name, weight in self.weights.items():
            score = sanitized[name]
            weighted_sum += score * weight
            weight_total += weight

        if weight_total <= 0.0:
            raise ValueError("AI scoring weights must sum to a positive value.")

        final_score = round(weighted_sum / weight_total, 2)
        final_score = max(0.0, min(100.0, final_score))

        breakdown: Dict[str, Any] = {
            "semantic_score": sanitized["semantic"],
            "skills_score": sanitized["skills"],
            "experience_score": sanitized["experience"],
            "education_score": sanitized["education"],
            "cgpa_score": sanitized["cgpa"],
            "weights": dict(self.weights),
            "final_ai_score": final_score,
            "component_scores": {name: sanitized[name] for name in self.weights},
        }
        return breakdown

    def _neutralize(self, value: Any) -> float:
        """Coerce a component value to a safe 0-100 float.

        - None / empty -> neutral score (e.g., 50) so absence doesn't zero it.
        - Out-of-range / non-numeric -> neutral score.
        """
        if value is None:
            return self.neutral_score
        if isinstance(value, bool):
            return self.neutral_score
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return self.neutral_score
        if not _isfinite(numeric):
            return self.neutral_score
        return max(0.0, min(100.0, numeric))


def _isfinite(value: float) -> bool:
    import math
    return math.isfinite(value)

