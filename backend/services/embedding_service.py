"""Embedding generation for semantic resume ranking.

Provider strategy (approved):
1. API-first (OpenAI / Gemini) when an API key is configured.
2. TF-IDF + NumPy fallback when no API key is available or the API fails.
3. Sentence Transformers as an OPTIONAL local enhancement only.

All implementations satisfy the same `EmbeddingService` interface so the rest
of the pipeline (SemanticMatcher, AIScoringService) never depends on a concrete
provider (Dependency Inversion / Strategy).
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
import re
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Sequence

from config import ai_scoring_config

logger = logging.getLogger(__name__)


class EmbeddingService(ABC):
    """Interface for embedding providers (Strategy)."""

    @abstractmethod
    def name(self) -> str:
        """Return a stable provider identifier used for cache keys."""

    @abstractmethod
    def embed(self, text: str) -> List[float]:
        """Return a dense embedding vector for the input text."""

    @abstractmethod
    def embed_many(self, texts: List[str]) -> List[List[float]]:
        """Return embeddings for a batch of texts (may use provider batching)."""

    @property
    def dimension(self) -> int:
        """Return the embedding dimension once known (default 0 until first embed)."""
        return 0


# --------------------------------------------------------------------------- #
# API-based embeddings (OpenAI / Gemini)                                      #
# --------------------------------------------------------------------------- #

class VectorAPIEmbeddingService(EmbeddingService):
    """Generate embeddings using the configured OpenAI or Gemini embeddings API."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self._dimension = 0

    def name(self) -> str:
        return "api"

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, text: str) -> List[float]:
        if os.getenv("GEMINI_API_KEY"):
            return self._embed_gemini(text)
        if os.getenv("OPENAI_API_KEY"):
            return self._embed_openai(text)
        raise RuntimeError("No OpenAI or Gemini API key configured for API embeddings.")

    def embed_many(self, texts: List[str]) -> List[List[float]]:
        results: List[List[float]] = []
        for text in texts:
            try:
                results.append(self.embed(text))
            except Exception as exc:
                self.logger.warning("API embedding failed for one item: %s", exc)
                results.append(self._fallback_vector(text))
        return results

    def _embed_openai(self, text: str) -> List[float]:
        try:
            import openai
        except Exception as exc:
            raise RuntimeError("openai package is not installed") from exc

        model = ai_scoring_config.openai_embedding_model
        client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        response = client.embeddings.create(model=model, input=text)
        vector = response.data[0].embedding
        self._dimension = len(vector)
        return list(vector)

    def _embed_gemini(self, text: str) -> List[float]:
        try:
            import google.genai as genai
        except Exception as exc:
            raise RuntimeError("google.genai is not installed") from exc

        model = ai_scoring_config.gemini_embedding_model
        client = genai.Client()
        result = client.models.embed_content(model=model, contents=text)
        # The genai client returns an EmbedContentResponse with .embeddings
        values = getattr(result, "embeddings", None)
        if values is None:
            # Some SDK versions expose .embedding directly
            direct = getattr(result, "embedding", None)
            if direct is not None:
                values = direct
        if values is None:
            raise RuntimeError("Gemini embedding response had no embeddings.")
        if hasattr(values, "values"):
            vector = list(values.values)
        else:
            first = values[0]
            vector = list(getattr(first, "values", first))
        self._dimension = len(vector)
        return vector

    def _fallback_vector(self, text: str) -> List[float]:
        """Deterministic pseudo-vector so batch calls stay resilient."""
        # Keep deterministic: hash-based bag-of-words over tokens mapped to a
        # fixed 384-dim space so the TF-IDF matcher can also consume it.
        tokens = _tokenize(text)
        vector = [0.0] * 384
        for token in tokens:
            idx = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16) % 384
            vector[idx] += 1.0
        return _normalize(vector)


# --------------------------------------------------------------------------- #
# TF-IDF + NumPy fallback embeddings (no external deps)                       #
# --------------------------------------------------------------------------- #

def _tokenize(text: str) -> List[str]:
    """Lowercase alphanumeric tokenization with common phrase merging."""
    lower = text.lower()
    tokens = re.findall(r"[a-z0-9+#.]+", lower)
    return tokens


def _normalize(vector: List[float]) -> List[float]:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


class TfidfEmbeddingService(EmbeddingService):
    """Pure NumPy TF-IDF embedding used as a dependency-free fallback.

    The service maintains a vocabulary built lazily from the documents it has
    seen. Because a full corpus isn't available in every call, we compute a
    self-contained TF-IDF style weighting: term frequency weighted by IDF where
    IDF is estimated from document counts accumulated at runtime. A fixed
    feature space (hash-bucket) keeps vectors comparable across calls.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        feature_size: int = 384,
        min_df: int = 1,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.feature_size = feature_size
        self.min_df = min_df
        self._doc_freq: Dict[str, int] = {}
        self._doc_count = 0
        self._seen_texts: Dict[str, List[float]] = {}
        self._dimension = feature_size

    def name(self) -> str:
        return "tfidf"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _update_corpus(self, texts: List[str]) -> None:
        """Update global document frequencies from the current batch."""
        for text in texts:
            unique = set(_tokenize(text))
            for token in unique:
                self._doc_freq[token] = self._doc_freq.get(token, 0) + 1
        self._doc_count += len(texts)

    def _idf(self, token: str) -> float:
        df = self._doc_freq.get(token, 0)
        if df < self.min_df:
            # No corpus yet (single embed call) or token unseen: fall back to a
            # neutral IDF of 1.0 so the vector is never all-zero.
            return 1.0
        return math.log((self._doc_count + 1) / (df + 1)) + 1.0

    def embed(self, text: str) -> List[float]:
        if text in self._seen_texts:
            return self._seen_texts[text]
        vector = self._embed_single(text)
        self._seen_texts[text] = vector
        return vector

    def embed_many(self, texts: List[str]) -> List[List[float]]:
        # Pre-scan corpus so IDF reflects the whole batch (better comparability).
        new_texts = [t for t in texts if t not in self._seen_texts]
        if new_texts:
            self._update_corpus(new_texts)
        vectors: List[List[float]] = []
        for text in texts:
            if text in self._seen_texts:
                vectors.append(self._seen_texts[text])
            else:
                vector = self._embed_single(text)
                self._seen_texts[text] = vector
                vectors.append(vector)
        return vectors

    def _embed_single(self, text: str) -> List[float]:
        tokens = _tokenize(text)
        if not tokens:
            return [0.0] * self.feature_size
        tf: Dict[str, int] = {}
        for token in tokens:
            tf[token] = tf.get(token, 0) + 1
        vector = [0.0] * self.feature_size
        for token, count in tf.items():
            idx = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16) % self.feature_size
            vector[idx] += count * self._idf(token)
        return _normalize(vector)


# --------------------------------------------------------------------------- #
# Optional local sentence-transformers embeddings                            #
# --------------------------------------------------------------------------- #

class LocalEmbeddingService(EmbeddingService):
    """Optional local embedding provider (sentence-transformers).

    Only activated when EMBEDDING_PROVIDER=local and the package is installed.
    This keeps the default install lightweight.
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.model_name = model_name or os.getenv("LOCAL_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        self._model = None
        self._dimension = 0

    def name(self) -> str:
        return f"local:{self.model_name}"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _get_model(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except Exception as exc:
                raise RuntimeError(
                    "sentence-transformers is not installed. "
                    "Install it (optional) or set EMBEDDING_PROVIDER=auto/tfidf."
                ) from exc
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed(self, text: str) -> List[float]:
        model = self._get_model()
        vector = model.encode(text).tolist()
        self._dimension = len(vector)
        return vector

    def embed_many(self, texts: List[str]) -> List[List[float]]:
        model = self._get_model()
        vectors = model.encode(texts).tolist()
        self._dimension = len(vectors[0]) if vectors else 0
        return vectors


# --------------------------------------------------------------------------- #
# Factory + cache wrapper                                                     #
# --------------------------------------------------------------------------- #

class EmbeddingServiceFactory:
    """Create the appropriate embedding service based on configuration."""

    @staticmethod
    def create(logger: Optional[logging.Logger] = None) -> EmbeddingService:
        logger = logger or logging.getLogger(__name__)
        resolved = ai_scoring_config.resolve_provider()
        logger.info("Resolved embedding provider: %s", resolved)

        if resolved == "api":
            return CachedEmbeddingService(VectorAPIEmbeddingService(logger=logger))
        if resolved == "local":
            return CachedEmbeddingService(LocalEmbeddingService(logger=logger))
        return CachedEmbeddingService(TfidfEmbeddingService(logger=logger))


class CachedEmbeddingService(EmbeddingService):
    """Decorator that caches embeddings keyed by (provider, model, text hash)."""

    def __init__(self, inner: EmbeddingService) -> None:
        self._inner = inner
        self._cache: Dict[str, List[float]] = {}

    def name(self) -> str:
        return self._inner.name()

    @property
    def dimension(self) -> int:
        return self._inner.dimension

    def _key(self, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{self.name()}:{digest}"

    def embed(self, text: str) -> List[float]:
        if not ai_scoring_config.enable_embedding_cache:
            return self._inner.embed(text)
        key = self._key(text)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        vector = self._inner.embed(text)
        self._cache[key] = vector
        return vector

    def embed_many(self, texts: List[str]) -> List[List[float]]:
        if not ai_scoring_config.enable_embedding_cache:
            return self._inner.embed_many(texts)
        uncached_indices = [
            idx for idx, text in enumerate(texts) if self._key(text) not in self._cache
        ]
        if uncached_indices:
            uncached_texts = [texts[idx] for idx in uncached_indices]
            vectors = self._inner.embed_many(uncached_texts)
            for idx, vector in zip(uncached_indices, vectors):
                self._cache[self._key(texts[idx])] = vector
        return [self._cache[self._key(text)] for text in texts]


def build_embedding_service(logger: Optional[logging.Logger] = None) -> EmbeddingService:
    """Convenience factory: build the configured embedding service (cached)."""
    return EmbeddingServiceFactory.create(logger=logger)
