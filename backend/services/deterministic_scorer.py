"""The single authoritative candidate score.

The score a candidate receives must be identical every time the same inputs are
scored, by any worker, on any machine, before and after a model upgrade. That is
a legal requirement in most hiring jurisdictions, not a nice-to-have: if a
candidate asks "why was I scored 82", the answer has to be reproducible.

This module is that answer. It is pure arithmetic -- no LLM, no randomness, no
wall-clock, no network. Given the same component scores it returns the same
total forever, and it exposes an ``inputs_hash`` so an auditor can prove the
number came from the inputs it claims.

The LLM is deliberately NOT allowed to produce the number. It receives the
already-computed total and writes prose about it. See
``agents/agentic_orchestrator.py`` for where that contract is enforced.

Design notes
------------
* Arithmetic uses ``Decimal`` with explicit ``ROUND_HALF_UP``. Floating point
  summation is order-dependent at the last bit, which is enough for two workers
  to disagree by 0.01 and for an auditor to call the system non-deterministic.
* Weights are expressed as points out of 100 (skills 25, experience 15,
  education 10, cgpa 10, semantic 40) because that is how hiring stakeholders
  reason about them, and it makes the breakdown readable in a tribunal.
* A missing component scores ``neutral_score`` (50 by default) rather than 0.
  Zeroing an absent field would punish a candidate for our extraction failure.
"""
from __future__ import annotations

import hashlib
import json
import logging
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Mapping, Optional

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_POINT_WEIGHTS",
    "SCORE_ENGINE_VERSION",
    "DeterministicScorer",
    "ScoreResult",
    "deterministic_scorer",
]

#: Bumped whenever the formula, weights, or rounding changes. Every stored score
#: records the version that produced it, so an old decision stays explainable
#: after the model evolves.
SCORE_ENGINE_VERSION = "1.0.0"

#: Canonical point allocation, out of a possible 100 points.
DEFAULT_POINT_WEIGHTS: Dict[str, float] = {
    "semantic": 40.0,
    "skills": 25.0,
    "experience": 15.0,
    "education": 10.0,
    "cgpa": 10.0,
}

#: Components in the order they are always reported, so output is stable.
_COMPONENT_ORDER: List[str] = ["semantic", "skills", "experience", "education", "cgpa"]

_CENT = Decimal("0.01")
_HUNDRED = Decimal("100")


class ScoreResult(dict):
    """A dict subclass so callers can keep using ``result["total"]``.

    Behaves exactly like the plain dict the previous implementation returned,
    but carries the version and input hash as attributes for audit logging.
    """

    __slots__ = ()


class DeterministicScorer:
    """Compute a reproducible 0-100 candidate score with a readable breakdown."""

    def __init__(
        self,
        weights: Optional[Mapping[str, float]] = None,
        neutral_score: float = 50.0,
        eligibility_threshold: float = 50.0,
    ) -> None:
        self.weights: Dict[str, float] = dict(weights or DEFAULT_POINT_WEIGHTS)
        self.neutral_score = float(neutral_score)
        self.eligibility_threshold = float(eligibility_threshold)
        self._validate_weights()

    def _validate_weights(self) -> None:
        missing = [name for name in _COMPONENT_ORDER if name not in self.weights]
        if missing:
            raise ValueError(f"Scoring weights are missing components: {missing}")
        total = sum(Decimal(str(value)) for value in self.weights.values())
        if total <= 0:
            raise ValueError("Scoring weights must sum to a positive value.")
        # Both a fraction set (0.40) and a point set (40.0) are valid; only warn
        # when the weights match neither convention.
        if abs(total - _HUNDRED) > Decimal("0.01") and abs(total - Decimal("1")) > Decimal("0.0001"):
            logger.warning(
                "Scoring weights sum to %s, which is neither 1.0 nor 100. "
                "Scores will be normalized onto a 100-point scale.",
                total,
            )


    # ------------------------------------------------------------------ #
    # Public API                                                          #
    # ------------------------------------------------------------------ #

    def score(self, components: Mapping[str, Any]) -> Dict[str, Any]:
        """Score one candidate from its component scores.

        ``components`` maps component name -> 0-100 value (or None when the
        component could not be computed).
        """
        if not isinstance(components, Mapping):
            raise TypeError("components must be a mapping of component name to score.")

        sanitized: Dict[str, float] = {
            name: self._neutralize(components.get(name)) for name in _COMPONENT_ORDER
        }

        # Normalize the configured weights onto a 100-point scale BEFORE any
        # points are computed. Rounding a fractional weight (0.15) to cents
        # first would lose half a point and shift the published total.
        weight_total = sum(
            Decimal(str(self.weights[name])) for name in _COMPONENT_ORDER
        )
        if weight_total <= 0:
            raise ValueError("Scoring weights must sum to a positive value.")
        scale = _HUNDRED / weight_total

        points: Dict[str, float] = {}
        total = Decimal("0")

        for name in _COMPONENT_ORDER:
            scaled_weight = Decimal(str(self.weights[name])) * scale
            component = Decimal(str(sanitized[name]))
            component_points = (component * scaled_weight / _HUNDRED).quantize(
                _CENT, ROUND_HALF_UP
            )
            points[name] = float(component_points)
            total += component_points

        total = total.quantize(_CENT, ROUND_HALF_UP)
        total = max(Decimal("0"), min(_HUNDRED, total))
        total_float = float(total)


        return {
            "total": total_float,
            "final_ai_score": total_float,
            "points": points,
            "components": sanitized,
            "component_scores": sanitized,
            "weights": dict(self.weights),
            "max_points": 100.0,
            "eligibility_threshold": self.eligibility_threshold,
            "eligible": total_float >= self.eligibility_threshold,
            "engine_version": SCORE_ENGINE_VERSION,
            "inputs_hash": self.inputs_hash(components),
            "deterministic": True,
        }

    def inputs_hash(self, components: Mapping[str, Any]) -> str:
        """Return a stable hash of the scoring inputs.

        Stored alongside every decision so anyone can re-run the engine on the
        recorded inputs and confirm the published score. The hash covers the
        weights and engine version too, so a formula change invalidates it
        rather than silently producing a different number under the same hash.
        """
        payload = {
            "engine_version": SCORE_ENGINE_VERSION,
            "weights": {name: self.weights[name] for name in _COMPONENT_ORDER},
            "neutral_score": self.neutral_score,
            "components": {
                name: self._canonical(self._neutralize(components.get(name)))
                for name in _COMPONENT_ORDER
            },
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------ #
    # Internal helpers                                                    #
    # ------------------------------------------------------------------ #

    def neutralize(self, value: Any) -> float:
        """Public wrapper so callers share one coercion rule with the engine."""
        return self._neutralize(value)

    @staticmethod
    def _canonical(value: float) -> str:
        """Render a float canonically so hashes do not drift on repr changes."""
        return format(Decimal(str(value)).quantize(_CENT, ROUND_HALF_UP), "f")

    def _neutralize(self, value: Any) -> float:
        """Coerce a component value to a safe 0-100 float.

        None, booleans, non-numerics, NaN, and infinities all become the neutral
        score. An absent component must never be silently treated as a failure.
        """
        if value is None or isinstance(value, bool):
            return self.neutral_score
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return self.neutral_score
        if numeric != numeric or numeric in (float("inf"), float("-inf")):
            return self.neutral_score
        return max(0.0, min(100.0, numeric))


def _build_default() -> DeterministicScorer:
    """Build the shared scorer from the central configuration.

    Imported lazily inside the function so this module stays importable without
    the full application config (useful for tests and one-off audits).
    """
    try:
        from config import ai_scoring_config

        return DeterministicScorer(
            weights=ai_scoring_config.weights,
            neutral_score=ai_scoring_config.neutral_score,
            eligibility_threshold=ai_scoring_config.eligibility_threshold,
        )
    except Exception as exc:  # pragma: no cover - config always available in app
        logger.warning("Falling back to built-in scoring config: %s", exc)
        return DeterministicScorer()


#: Module-level singleton. One scorer instance means one formula, everywhere.
deterministic_scorer = _build_default()
