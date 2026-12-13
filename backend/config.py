"""Central configuration for the AI-Powered Resume Ranking pipeline (Phase 4).

All weights, provider selection, and feature flags for semantic ranking live
here so they can be tuned from a single file without touching the scoring logic.
"""
from __future__ import annotations

import os
from typing import Any, Dict


class AIScoringConfig:
    """Configuration singleton for the AI resume ranking pipeline."""

    def __init__(self) -> None:
        # Feature flag: when "true" (default) use semantic ranking; otherwise
        # fall back to the legacy keyword-based matcher.
        self.enable_semantic_ranking: bool = (
            os.getenv("ENABLE_SEMANTIC_RANKING", "true").lower() == "true"
        )

        # Embedding provider selection: "auto" → API first, TF-IDF fallback.
        # Allowed: "auto", "api", "tfidf", "local".
        self.embedding_provider: str = os.getenv("EMBEDDING_PROVIDER", "auto")

        # Weighted fusion of the final AI score (0-100). Must sum to ~1.0.
        self.weights: Dict[str, float] = {
            "semantic": 0.40,
            "skills": 0.25,
            "experience": 0.15,
            "education": 0.10,
            "cgpa": 0.10,
        }

        # Neutral score used when a component cannot be computed (missing data)
        # so the final score stays stable and never produces NaN.
        self.neutral_score: float = 50.0

        # Vector API model names (used when an API key is present).
        self.openai_embedding_model: str = os.getenv(
            "OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"
        )
        self.gemini_embedding_model: str = os.getenv(
            "GEMINI_EMBEDDING_MODEL", "text-embedding-004"
        )

        # Threshold at or above which a candidate is considered eligible.
        self.eligibility_threshold: float = 50.0

        # Whether to cache computed embeddings keyed by (provider, model, text).
        self.enable_embedding_cache: bool = (
            os.getenv("ENABLE_EMBEDDING_CACHE", "true").lower() == "true"
        )

    def provider_available(self, provider: str) -> bool:
        """Return True when the given embedding provider can be used."""
        if provider == "api":
            return bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"))
        if provider == "tfidf":
            return True
        if provider == "local":
            try:
                import sentence_transformers  # noqa: F401
                return True
            except Exception:
                return False
        return False

    def resolve_provider(self) -> str:
        """Resolve the effective embedding provider to use.

        - "auto"      → "api" if an API key exists, else "tfidf".
        - "api"       → "api" if a key exists, else "tfidf".
        - "tfidf"     → "tfidf".
        - "local"     → "local" if sentence-transformers is installed, else "tfidf".
        """
        requested = self.embedding_provider
        if requested == "auto":
            if self.provider_available("api"):
                return "api"
            return "tfidf"
        if requested == "api":
            return "api" if self.provider_available("api") else "tfidf"
        if requested == "local":
            return "local" if self.provider_available("local") else "tfidf"
        return "tfidf"

    def to_dict(self) -> Dict[str, Any]:
        """Return a serializable snapshot of the configuration (for logging/debug)."""
        return {
            "enable_semantic_ranking": self.enable_semantic_ranking,
            "embedding_provider": self.embedding_provider,
            "resolved_provider": self.resolve_provider(),
            "weights": self.weights,
            "neutral_score": self.neutral_score,
            "eligibility_threshold": self.eligibility_threshold,
            "openai_embedding_model": self.openai_embedding_model,
            "gemini_embedding_model": self.gemini_embedding_model,
            "enable_embedding_cache": self.enable_embedding_cache,
        }


# Module-level singleton so the whole app shares one configuration.
ai_scoring_config = AIScoringConfig()
