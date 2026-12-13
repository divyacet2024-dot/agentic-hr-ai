"""RAGService for the Enterprise RAG Knowledge Base (Phase 7).

Top-level reusable orchestrator for the Retrieval-Augmented Generation
pipeline. It composes the individual RAG modules:

  Upload Document
  → Parse Text (DocumentParser)
  → Chunk Text (DocumentChunker)
  → Generate Embeddings (EmbeddingService — REUSED from Phase 4)
  → Store in Vector Store (VectorStoreManager)
  → Retrieve Relevant Chunks (RetrievalService)
  → Generate AI Answer with Citations (AnswerGenerator)

RAGService depends on abstractions, not concrete providers (Dependency
Inversion), and contains no business logic of its own — it only orchestrates.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Optional

from rag.config import rag_config
from rag.answer_generator import AnswerGenerator
from rag.chunker import DocumentChunker
from rag.document_parser import DocumentParser
from rag.knowledge_manager import KnowledgeManager
from rag.models import RAGAnswer, RetrievalHit
from rag.retriever import RetrievalService
from rag.vector_store import VectorStoreManager

# Reused Phase 4 component (single source of truth for embeddings).
from services.embedding_service import EmbeddingService, build_embedding_service


class RAGService:
    """Reusable orchestrator for the RAG pipeline."""

    def __init__(
        self,
        embedding_service: Optional[EmbeddingService] = None,
        document_parser: Optional[DocumentParser] = None,
        chunker: Optional[DocumentChunker] = None,
        vector_store: Optional[VectorStoreManager] = None,
        retriever: Optional[RetrievalService] = None,
        answer_generator: Optional[AnswerGenerator] = None,
        knowledge_manager: Optional[KnowledgeManager] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.embedding_service = embedding_service or build_embedding_service(logger=self.logger)
        self.document_parser = document_parser or DocumentParser(logger=self.logger)
        self.chunker = chunker or DocumentChunker(logger=self.logger)
        self.vector_store = vector_store or VectorStoreManager(logger=self.logger)
        self.retriever = retriever or RetrievalService(vector_store=self.vector_store, logger=self.logger)
        self.answer_generator = answer_generator or AnswerGenerator(logger=self.logger)
        self.knowledge_manager = knowledge_manager or KnowledgeManager(vector_store=self.vector_store, logger=self.logger)
        rag_config.ensure_dirs()

    # ------------------------------------------------------------------ #
    # Ingestion                                                           #
    # ------------------------------------------------------------------ #

    def ingest_document(self, knowledge_base: str, file_path: str | Path) -> dict:
        """Ingest a document into a knowledge base.

        Pipeline: parse → chunk → embed → store.

        Args:
            knowledge_base: The KB slug.
            file_path: Path to the uploaded PDF/DOCX/TXT file.

        Returns:
            A dict describing the ingestion result and final indexing status.
        """
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            return self._fail_result("", knowledge_base, f"File not found: {path}")

        if not rag_config.kb_slug_valid(knowledge_base):
            return self._fail_result("", knowledge_base, f"Unknown knowledge base: {knowledge_base}")

        extension = path.suffix.lower()
        if extension not in rag_config.supported_extensions:
            return self._fail_result(
                "",
                knowledge_base,
                f"Unsupported document type '{extension}'. Supported: {rag_config.supported_extensions}",
            )

        # Move the file into the KB documents directory.
        stored_path = self._store_file(knowledge_base, path)
        record = self.knowledge_manager.create_document(
            knowledge_base=knowledge_base,
            filename=path.name,
            stored_path=str(stored_path),
            file_extension=extension,
        )
        self.knowledge_manager.mark_indexing(record.document_id, knowledge_base)

        try:
            # 2. Parse text
            text, page_count = self.document_parser.extract_text(stored_path)
            text = self.document_parser.normalize_text(text)
            if not text:
                raise ValueError("No extractable text found in the document.")

            # 3. Chunk text
            chunks = self.chunker.chunk(
                text=text,
                document_id=record.document_id,
                knowledge_base=knowledge_base,
                source=path.name,
                page_number=page_count if page_count > 0 else None,
            )
            if not chunks:
                raise ValueError("Document produced no chunks.")

            # 4. Generate embeddings (REUSED EmbeddingService)
            chunk_texts = [c.text for c in chunks]
            embeddings = self.embedding_service.embed_many(chunk_texts)

            # 5. Store in vector store
            stored = self.vector_store.insert_document(
                knowledge_base=knowledge_base,
                document_id=record.document_id,
                chunks=chunks,
                embeddings=embeddings,
            )
            if stored == 0:
                raise ValueError("No chunks were stored in the vector store.")

            record = self.knowledge_manager.mark_ready(
                record.document_id,
                knowledge_base,
                page_count=page_count,
                chunk_count=stored,
            )
            return {
                "status": "success",
                "document_id": record.document_id,
                "knowledge_base": knowledge_base,
                "filename": path.name,
                "indexing_status": record.status,
                "page_count": page_count,
                "chunk_count": stored,
            }
        except Exception as exc:
            self.logger.exception("Document ingestion failed: %s", exc)
            failed = self.knowledge_manager.mark_failed(record.document_id, knowledge_base, str(exc))
            return {
                "status": "error",
                "document_id": record.document_id,
                "knowledge_base": knowledge_base,
                "filename": path.name,
                "indexing_status": failed.status if failed else "FAILED",
                "error": str(exc),
            }

    # ------------------------------------------------------------------ #
    # Query                                                               #
    # ------------------------------------------------------------------ #

    def answer_question(self, knowledge_base: str, question: str, top_k: Optional[int] = None) -> RAGAnswer:
        """Answer a question against a knowledge base.

        Pipeline: embed query → retrieve → generate answer with citations.
        """
        if not rag_config.kb_slug_valid(knowledge_base):
            return RAGAnswer(
                answer=f"Unknown knowledge base: {knowledge_base}",
                confidence=0.0,
                used_fallback=True,
                mode="extractive",
            )

        if self.vector_store.count_chunks(knowledge_base) == 0:
            return RAGAnswer(
                answer=(
                    "I can't confirm this policy because no documents are indexed in this "
                    "knowledge base yet. Please ask HR or add the current policy document."
                ),
                confidence=0.0,
                used_fallback=True,
                mode="extractive",
            )

        # Embed the query (REUSED EmbeddingService).
        query_embedding = self.embedding_service.embed(question)

        # Retrieve relevant chunks.
        hits: list[RetrievalHit] = self.retriever.retrieve(
            knowledge_base=knowledge_base,
            query_embedding=query_embedding,
            top_k=top_k,
        )

        # Generate the answer with citations.
        return self.answer_generator.generate(question, hits, knowledge_base)

    # ------------------------------------------------------------------ #
    # Helpers                                                             #
    # ------------------------------------------------------------------ #

    def _store_file(self, knowledge_base: str, path: Path) -> Path:
        """Copy the uploaded file into the KB documents directory."""
        kb_dir = rag_config.documents_dir / rag_config.kb_slug(knowledge_base)
        kb_dir.mkdir(parents=True, exist_ok=True)
        destination = kb_dir / path.name
        if destination != path:
            shutil.copy(path, destination)
        return destination

    def _fail_result(self, document_id: str, knowledge_base: str, error: str) -> dict:
        return {
            "status": "error",
            "document_id": document_id,
            "knowledge_base": knowledge_base,
            "filename": "",
            "indexing_status": "FAILED",
            "error": error,
        }


# Module-level singleton for reuse.
rag_service = RAGService()
