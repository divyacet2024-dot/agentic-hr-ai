"""Domain models for the Enterprise RAG Knowledge Base (Phase 7).

These dataclasses define the structured contract shared across the RAG
pipeline: document records, text chunks, retrieval results, and generated
answers with citations.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


class IndexingStatus:
    """Indexing status values for a knowledge document."""

    PENDING = "PENDING"
    INDEXING = "INDEXING"
    READY = "READY"
    FAILED = "FAILED"


@dataclass
class DocumentRecord:
    """Metadata for an uploaded knowledge document."""

    document_id: str
    knowledge_base: str
    filename: str
    file_extension: str
    stored_path: str
    status: str = IndexingStatus.PENDING
    page_count: int = 0
    chunk_count: int = 0
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "document_id": self.document_id,
            "knowledge_base": self.knowledge_base,
            "filename": self.filename,
            "file_extension": self.file_extension,
            "stored_path": self.stored_path,
            "status": self.status,
            "page_count": self.page_count,
            "chunk_count": self.chunk_count,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class TextChunk:
    """A single chunk of parsed document text."""

    chunk_id: str
    document_id: str
    knowledge_base: str
    text: str
    index: int
    page_number: Optional[int] = None
    source: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "knowledge_base": self.knowledge_base,
            "index": self.index,
            "page_number": self.page_number,
            "source": self.source,
            "text": self.text,
        }


@dataclass
class RetrievalHit:
    """A retrieved chunk with its similarity score."""

    chunk: TextChunk
    score: float
    document_id: str
    source: str
    page_number: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "score": round(self.score, 2),
            "document_id": self.document_id,
            "source": self.source,
            "page_number": self.page_number,
            "text": self.chunk.text,
        }


@dataclass
class Citation:
    """A citation linking an answer back to a source document."""

    document_id: str
    source: str
    page_number: Optional[int] = None
    score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "document_id": self.document_id,
            "source": self.source,
            "page_number": self.page_number,
            "score": round(self.score, 2),
        }


@dataclass
class RAGAnswer:
    """The final answer returned by the RAG pipeline."""

    answer: str
    confidence: float
    citations: List[Citation] = field(default_factory=list)
    hits: List[RetrievalHit] = field(default_factory=list)
    used_fallback: bool = False
    mode: str = "llm"  # "llm" | "extractive"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "answer": self.answer,
            "confidence": round(self.confidence, 2),
            "citations": [c.to_dict() for c in self.citations],
            "hits": [h.to_dict() for h in self.hits],
            "used_fallback": self.used_fallback,
            "mode": self.mode,
        }
