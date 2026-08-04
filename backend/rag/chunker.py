"""DocumentChunker for the Enterprise RAG Knowledge Base (Phase 7).

Splits parsed document text into ordered, overlapping chunks suitable for
embedding and retrieval. The chunker is token-aware using a word-based
approximation (a token ≈ a word for the supported document corpus).

Single responsibility (SOLID): chunking text ONLY. It has no knowledge of
embeddings, storage, or retrieval.
"""
from __future__ import annotations

import logging
from typing import List, Optional

from rag.config import rag_config
from rag.models import TextChunk


class DocumentChunker:
    """Token-aware chunking with overlap."""

    def __init__(
        self,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.chunk_size = chunk_size or rag_config.chunk_size
        self.overlap = chunk_overlap or rag_config.chunk_overlap
        self.logger = logger or logging.getLogger(__name__)

        if self.overlap >= self.chunk_size:
            self.overlap = max(1, self.chunk_size // 4)

    def chunk(
        self,
        text: str,
        document_id: str,
        knowledge_base: str,
        source: str = "",
        page_number: Optional[int] = None,
    ) -> List[TextChunk]:
        """Split normalized text into ordered chunks.

        Args:
            text: The normalized document text.
            document_id: The owning document id.
            knowledge_base: The knowledge base slug.
            source: Human-readable source label (e.g. filename).
            page_number: Optional page number to attach to all chunks.

        Returns:
            A list of TextChunk in document order.
        """
        if not text or not text.strip():
            return []

        words = text.split()
        if not words:
            return []

        chunks: List[TextChunk] = []
        start = 0

        while start < len(words):
            end = min(start + self.chunk_size, len(words))
            chunk_words = words[start:end]
            chunk_text = " ".join(chunk_words).strip()

            if chunk_text:
                chunks.append(
                    TextChunk(
                        chunk_id=f"{document_id}:{start}",
                        document_id=document_id,
                        knowledge_base=knowledge_base,
                        text=chunk_text,
                        index=len(chunks),
                        page_number=page_number,
                        source=source,
                    )
                )

            if end >= len(words):
                break

            # Advance with overlap so the next window starts `overlap` words
            # before the current end.
            start = start + (self.chunk_size - self.overlap)

        return chunks


# Module-level singleton for reuse.
document_chunker = DocumentChunker()
