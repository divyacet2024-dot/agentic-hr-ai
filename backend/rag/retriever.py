"""RetrievalService for the Enterprise RAG Knowledge Base (Phase 7).

Given a query embedding, retrieves the top-k most relevant chunks from a
knowledge base using the vector store's cosine similarity search, and wraps
them as RetrievalHit domain objects.

Single responsibility (SOLID): retrieval ONLY. It has no knowledge of
parsing, chunking, embedding generation, or answer synthesis.
"""
from __future__ import annotations

import logging
from typing import List, Optional

from rag.config import rag_config
from rag.models import RetrievalHit, TextChunk
from rag.vector_store import VectorStoreManager


class RetrievalService:
    """Top-k retrieval of relevant chunks for a query embedding."""

    def __init__(
        self,
        vector_store: Optional[VectorStoreManager] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.vector_store = vector_store or VectorStoreManager()
        self.logger = logger or logging.getLogger(__name__)

    def retrieve(
        self,
        knowledge_base: str,
        query_embedding: List[float],
        top_k: Optional[int] = None,
        min_similarity: Optional[float] = None,
    ) -> List[RetrievalHit]:
        """Retrieve the top-k chunks for a query embedding.

        Args:
            knowledge_base: The KB slug to search.
            query_embedding: The embedding vector of the question.
            top_k: Number of results to return (default from config).
            min_similarity: Minimum similarity threshold (default from config).

        Returns:
            A list of RetrievalHit sorted by descending similarity.
        """
        top_k = top_k or rag_config.default_top_k
        min_sim = min_similarity if min_similarity is not None else rag_config.min_similarity

        records = self.vector_store.search(
            knowledge_base=knowledge_base,
            query_embedding=query_embedding,
            top_k=top_k,
            min_similarity=min_sim,
        )

        hits: List[RetrievalHit] = []
        for record in records:
            chunk = TextChunk(
                chunk_id=record.get("chunk_id", ""),
                document_id=record.get("document_id", ""),
                knowledge_base=knowledge_base,
                text=record.get("text", ""),
                index=record.get("index", 0),
                page_number=record.get("page_number"),
                source=record.get("source", ""),
            )
            hits.append(
                RetrievalHit(
                    chunk=chunk,
                    score=float(record.get("score", 0.0)),
                    document_id=chunk.document_id,
                    source=chunk.source,
                    page_number=chunk.page_number,
                )
            )

        return hits


# Module-level singleton for reuse.
retrieval_service = RetrievalService()
