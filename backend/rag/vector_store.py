"""VectorStoreManager for the Enterprise RAG Knowledge Base (Phase 7).

Persists chunk embeddings per knowledge base using lightweight JSON files
(matching the project's existing lightweight persistence pattern) and computes
cosine similarity using NumPy.

Each knowledge base has one index file:
    <index_dir>/<kb_slug>.json

File layout:
    {
      "knowledge_base": "hr_policies",
      "dimension": 384,
      "chunks": [
        {
          "chunk_id": "...", "document_id": "...", "index": 0,
          "page_number": null, "source": "...", "text": "...",
          "embedding": [ ... ]
        }
      ]
    }

Single responsibility (SOLID): persistence + cosine math ONLY. It has no
knowledge of parsing, chunking, or answer generation.
"""
from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from rag.config import rag_config
from rag.models import TextChunk

try:
    import numpy as np
    _HAS_NUMPY = True
except Exception:  # pragma: no cover - numpy is a declared dependency
    _HAS_NUMPY = False


class VectorStoreManager:
    """JSON-file-backed vector store with cosine similarity."""

    def __init__(
        self,
        index_dir: Optional[Path] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.index_dir = Path(index_dir) if index_dir else rag_config.index_dir
        self.logger = logger or logging.getLogger(__name__)
        rag_config.ensure_dirs()

    # ------------------------------------------------------------------ #
    # Public API                                                          #
    # ------------------------------------------------------------------ #

    def insert_document(
        self,
        knowledge_base: str,
        document_id: str,
        chunks: List[TextChunk],
        embeddings: List[List[float]],
    ) -> int:
        """Store a document's chunks and embeddings into the KB index.

        Args:
            knowledge_base: The KB slug.
            document_id: The owning document id.
            chunks: Ordered TextChunks for the document.
            embeddings: Parallel list of embedding vectors.

        Returns:
            The number of chunks stored.
        """
        if not chunks or not embeddings or len(chunks) != len(embeddings):
            return 0

        index = self._load_index(knowledge_base)
        dimension = len(embeddings[0]) if embeddings else 0

        # Remove any previously indexed chunks for this document (re-index).
        index["chunks"] = [
            c for c in index.get("chunks", []) if c.get("document_id") != document_id
        ]

        for chunk, embedding in zip(chunks, embeddings):
            index["chunks"].append(
                {
                    "chunk_id": chunk.chunk_id,
                    "document_id": chunk.document_id,
                    "index": chunk.index,
                    "page_number": chunk.page_number,
                    "source": chunk.source,
                    "text": chunk.text,
                    "embedding": embedding,
                }
            )

        index["dimension"] = dimension
        self._save_index(knowledge_base, index)
        return len(embeddings)

    def delete_document(self, knowledge_base: str, document_id: str) -> bool:
        """Remove all chunks for a document from the KB index."""
        index = self._load_index(knowledge_base)
        before = len(index.get("chunks", []))
        index["chunks"] = [
            c for c in index.get("chunks", []) if c.get("document_id") != document_id
        ]
        after = len(index.get("chunks", []))
        if before != after:
            self._save_index(knowledge_base, index)
        return before != after

    def search(
        self,
        knowledge_base: str,
        query_embedding: List[float],
        top_k: int = 4,
        min_similarity: float = 0.0,
    ) -> List[Dict[str, Any]]:
        """Return the top-k most similar chunks for a query embedding.

        Returns:
            A list of dicts with keys: chunk_id, document_id, index,
            page_number, source, text, score.
        """
        index = self._load_index(knowledge_base)
        chunks = index.get("chunks", [])
        if not chunks:
            return []

        scored: List[Tuple[float, Dict[str, Any]]] = []
        for chunk in chunks:
            embedding = chunk.get("embedding")
            if not embedding:
                continue
            score = self.cosine_similarity(query_embedding, embedding)
            if score >= min_similarity:
                record = {
                    "chunk_id": chunk.get("chunk_id"),
                    "document_id": chunk.get("document_id"),
                    "index": chunk.get("index"),
                    "page_number": chunk.get("page_number"),
                    "source": chunk.get("source"),
                    "text": chunk.get("text"),
                    "score": round(score, 4),
                }
                scored.append((score, record))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [record for _, record in scored[:top_k]]

    def count_documents(self, knowledge_base: str) -> int:
        """Return the number of distinct documents indexed in a KB."""
        index = self._load_index(knowledge_base)
        doc_ids = {c.get("document_id") for c in index.get("chunks", []) if c.get("document_id")}
        return len(doc_ids)

    def count_chunks(self, knowledge_base: str) -> int:
        """Return the number of chunks indexed in a KB."""
        return len(self._load_index(knowledge_base).get("chunks", []))

    def list_document_ids(self, knowledge_base: str) -> List[str]:
        """Return distinct document ids indexed in a KB."""
        index = self._load_index(knowledge_base)
        seen: List[str] = []
        for c in index.get("chunks", []):
            doc_id = c.get("document_id")
            if doc_id and doc_id not in seen:
                seen.append(doc_id)
        return seen

    # ------------------------------------------------------------------ #
    # Cosine similarity helpers                                           #
    # ------------------------------------------------------------------ #

    @staticmethod
    def cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
        """Return cosine similarity scaled to 0-100.

        Handles dimension mismatch and zero vectors gracefully (returns 0).
        """
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0

        if _HAS_NUMPY:
            a = np.asarray(vec_a, dtype=np.float64)
            b = np.asarray(vec_b, dtype=np.float64)
            denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1e-9
            return float(np.dot(a, b) / denom * 100.0)

        # Pure-Python fallback.
        dot = sum(x * y for x, y in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(x * x for x in vec_a)) or 1e-9
        norm_b = math.sqrt(sum(y * y for y in vec_b)) or 1e-9
        return float((dot / (norm_a * norm_b)) * 100.0)

    # ------------------------------------------------------------------ #
    # Persistence                                                         #
    # ------------------------------------------------------------------ #

    def _index_path(self, knowledge_base: str) -> Path:
        return self.index_dir / f"{rag_config.kb_slug(knowledge_base)}.json"

    def _load_index(self, knowledge_base: str) -> Dict[str, Any]:
        path = self._index_path(knowledge_base)
        if path.exists():
            try:
                with path.open("r", encoding="utf-8") as handle:
                    return json.load(handle)
            except Exception as exc:
                self.logger.warning("Failed to read index %s: %s", path, exc)
                return {"knowledge_base": rag_config.kb_slug(knowledge_base), "dimension": 0, "chunks": []}
        return {"knowledge_base": rag_config.kb_slug(knowledge_base), "dimension": 0, "chunks": []}

    def _save_index(self, knowledge_base: str, index: Dict[str, Any]) -> None:
        path = self._index_path(knowledge_base)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(index, handle, ensure_ascii=False)
        tmp.replace(path)


# Module-level singleton for reuse.
vector_store = VectorStoreManager()
