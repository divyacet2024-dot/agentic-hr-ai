"""Enterprise RAG Knowledge Base package (Phase 7).

Provides a reusable Retrieval-Augmented Generation pipeline that lets
RecruitAI answer HR questions using uploaded company documents.

Public exports:
  - RAGService / rag_service        : top-level orchestrator
  - KnowledgeManager / knowledge_manager : KB + document lifecycle
  - DocumentChunker / document_chunker   : text chunking
  - VectorStoreManager / vector_store    : vector persistence
  - RetrievalService / retrieval_service : retrieval
  - DocumentParser / document_parser     : file → text
  - AnswerGenerator / answer_generator   : answer + citations
  - RAGConfig / rag_config               : configuration
"""
from __future__ import annotations

from rag.answer_generator import AnswerGenerator, answer_generator
from rag.chunker import DocumentChunker, document_chunker
from rag.config import RAGConfig, rag_config
from rag.document_parser import DocumentParser, document_parser
from rag.knowledge_manager import KnowledgeManager, knowledge_manager
from rag.models import (
    Citation,
    DocumentRecord,
    IndexingStatus,
    RAGAnswer,
    RetrievalHit,
    TextChunk,
)
from rag.rag_service import RAGService, rag_service
from rag.retriever import RetrievalService, retrieval_service
from rag.vector_store import VectorStoreManager, vector_store

__all__ = [
    "RAGService",
    "rag_service",
    "KnowledgeManager",
    "knowledge_manager",
    "DocumentChunker",
    "document_chunker",
    "VectorStoreManager",
    "vector_store",
    "RetrievalService",
    "retrieval_service",
    "DocumentParser",
    "document_parser",
    "AnswerGenerator",
    "answer_generator",
    "RAGConfig",
    "rag_config",
    "Citation",
    "DocumentRecord",
    "IndexingStatus",
    "RAGAnswer",
    "RetrievalHit",
    "TextChunk",
]
