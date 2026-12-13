"""KnowledgeManager for the Enterprise RAG Knowledge Base (Phase 7).

Manages the lifecycle of knowledge documents and knowledge bases:
- Registers the supported knowledge bases.
- Tracks document indexing status (PENDING → INDEXING → READY / FAILED).
- Stores document metadata as JSON files per knowledge base.
- Coordinates document ingestion by delegating pipeline steps to the vector
  store (single source of truth for persistence).

Single responsibility (SOLID): knowledge base + document lifecycle ONLY.
It does not contain parsing/chunking/embedding/answering internals.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from rag.config import rag_config
from rag.models import DocumentRecord, IndexingStatus
from rag.vector_store import VectorStoreManager


class KnowledgeManager:
    """Registry and lifecycle manager for knowledge bases and documents."""

    def __init__(
        self,
        vector_store: Optional[VectorStoreManager] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.vector_store = vector_store or VectorStoreManager()
        self.logger = logger or logging.getLogger(__name__)
        rag_config.ensure_dirs()

    # ------------------------------------------------------------------ #
    # Knowledge base registry                                             #
    # ------------------------------------------------------------------ #

    def list_knowledge_bases(self) -> List[Dict[str, Any]]:
        """Return the configured knowledge bases with labels and doc counts."""
        result = []
        for slug in rag_config.knowledge_bases():
            label = rag_config.knowledge_base_labels().get(slug, slug)
            try:
                doc_count = self.vector_store.count_documents(slug)
            except Exception:
                doc_count = 0
            result.append(
                {
                    "slug": slug,
                    "label": label,
                    "document_count": doc_count,
                }
            )
        return result

    def ensure_knowledge_base(self, knowledge_base: str) -> bool:
        """Return True when the KB slug is valid and initialized."""
        if not rag_config.kb_slug_valid(knowledge_base):
            self.logger.warning("Unknown knowledge base: %s", knowledge_base)
            return False
        return True

    # ------------------------------------------------------------------ #
    # Document lifecycle                                                  #
    # ------------------------------------------------------------------ #

    def create_document(
        self,
        knowledge_base: str,
        filename: str,
        stored_path: str,
        file_extension: str,
    ) -> DocumentRecord:
        """Create a new document record in PENDING status."""
        document_id = uuid.uuid4().hex
        record = DocumentRecord(
            document_id=document_id,
            knowledge_base=knowledge_base,
            filename=filename,
            file_extension=file_extension,
            stored_path=stored_path,
            status=IndexingStatus.PENDING,
        )
        self._save_metadata(record)
        return record

    def mark_indexing(self, document_id: str, knowledge_base: str) -> Optional[DocumentRecord]:
        """Transition a document to INDEXING status."""
        record = self.get_document(knowledge_base, document_id)
        if record is None:
            return None
        record.status = IndexingStatus.INDEXING
        record.updated_at = time.time()
        self._save_metadata(record)
        return record

    def mark_ready(
        self,
        document_id: str,
        knowledge_base: str,
        page_count: int = 0,
        chunk_count: int = 0,
    ) -> Optional[DocumentRecord]:
        """Transition a document to READY status."""
        record = self.get_document(knowledge_base, document_id)
        if record is None:
            return None
        record.status = IndexingStatus.READY
        record.page_count = page_count
        record.chunk_count = chunk_count
        record.error = None
        record.updated_at = time.time()
        self._save_metadata(record)
        return record

    def mark_failed(
        self,
        document_id: str,
        knowledge_base: str,
        error: str,
    ) -> Optional[DocumentRecord]:
        """Transition a document to FAILED status with an error message."""
        record = self.get_document(knowledge_base, document_id)
        if record is None:
            return None
        record.status = IndexingStatus.FAILED
        record.error = error
        record.updated_at = time.time()
        self._save_metadata(record)
        return record

    def get_document(self, knowledge_base: str, document_id: str) -> Optional[DocumentRecord]:
        """Return a document record or None."""
        for record in self.list_documents(knowledge_base):
            if record.document_id == document_id:
                return record
        return None

    def list_documents(self, knowledge_base: str) -> List[DocumentRecord]:
        """Return all document records for a KB (most recent first)."""
        path = self._metadata_path(knowledge_base)
        if not path.exists():
            return []
        try:
            with path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception as exc:
            self.logger.warning("Failed to read document metadata %s: %s", path, exc)
            return []
        records = [DocumentRecord(**item) for item in raw.get("documents", [])]
        records.sort(key=lambda r: r.created_at, reverse=True)
        return records

    def delete_document(self, knowledge_base: str, document_id: str) -> bool:
        """Delete a document's metadata and index entries."""
        removed = self.vector_store.delete_document(knowledge_base, document_id)
        records = [r for r in self.list_documents(knowledge_base) if r.document_id != document_id]
        self._save_records(knowledge_base, records)
        return removed

    # ------------------------------------------------------------------ #
    # Persistence                                                         #
    # ------------------------------------------------------------------ #

    def _metadata_path(self, knowledge_base: str) -> Path:
        return rag_config.documents_dir / f"{rag_config.kb_slug(knowledge_base)}.json"

    def _save_metadata(self, record: DocumentRecord) -> None:
        records = [r for r in self.list_documents(record.knowledge_base) if r.document_id != record.document_id]
        records.append(record)
        self._save_records(record.knowledge_base, records)

    def _save_records(self, knowledge_base: str, records: List[DocumentRecord]) -> None:
        path = self._metadata_path(knowledge_base)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"knowledge_base": rag_config.kb_slug(knowledge_base), "documents": [r.to_dict() for r in records]}
        tmp = path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        tmp.replace(path)


# Module-level singleton for reuse.
knowledge_manager = KnowledgeManager()
