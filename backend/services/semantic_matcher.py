"""Semantic similarity matching between resume and job-description embeddings.

Single responsibility: compute a cosine-similarity score in the 0-100 range
between two normalized embedding vectors. It is deliberately decoupled from
embedding generation (which lives in `embedding_service`) and from the final
score fusion (which lives in `ai_scorer`).
"""
from __future__ import annotations

import logging
import math
from typing import List, Optional, Sequence


class SemanticMatcher:
    """Compute cosine similarity (0-100) between two embedding vectors."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self._eps = 1e-9

    def cosine_similarity(self, vector_a: Sequence[float], vector_b: Sequence[float]) -> float:
        """Return cosine similarity in [0, 1] with numerical stability guards."""
        if not vector_a or not vector_b:
            return 0.0
        if len(vector_a) != len(vector_b):
            norm_a = _norm(vector_a)
            norm_b = _norm(vector_b)
            if norm_a == 0.0 or norm_b == 0.0:
                return 0.0
            # Fall back to a bounded dot-product over the common length.
            common = min(len(vector_a), len(vector_b))
            dot = sum(vector_a[i] * vector_b[i] for i in range(common))
            return max(0.0, min(1.0, dot / (norm_a * norm_b + self._eps)))

        dot = sum(a * b for a, b in zip(vector_a, vector_b))
        norm_a = _norm(vector_a)
        norm_b = _norm(vector_b)
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        raw = dot / (norm_a * norm_b + self._eps)
        # Clamp to guard against tiny floating-point drift outside [-1, 1].
        return max(0.0, min(1.0, raw))

    def similarity_score(self, vector_a: Sequence[float], vector_b: Sequence[float]) -> float:
        """Return the semantic similarity as a 0-100 score."""
        return round(self.cosine_similarity(vector_a, vector_b) * 100.0, 2)

    def match_resume_to_job(
        self,
        resume_vector: Sequence[float],
        job_vector: Sequence[float],
    ) -> float:
        """Convenience wrapper that returns a 0-100 semantic score for a resume."""
        return self.similarity_score(resume_vector, job_vector)


def _norm(vector: Sequence[float]) -> float:
    return math.sqrt(sum(v * v for v in vector))


def _normalize(vector: List[float]) -> List[float]:
    norm = _norm(vector)
    if norm == 0.0:
        return vector
    return [v / norm for v in vector]
