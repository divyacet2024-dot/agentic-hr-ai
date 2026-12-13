"""Central configuration for the Enterprise RAG Knowledge Base (Phase 7).

All knowledge base slugs, chunking parameters, retrieval top-k, store paths,
and feature flags live here so they can be tuned from a single file without
touching the RAG pipeline logic.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List


class RAGConfig:
    """Configuration singleton for the RAG layer."""

    def __init__(self) -> None:
        # Feature flag: when "true" (default) the RAG knowledge base is enabled.
        self.enable_rag: bool = os.getenv("ENABLE_RAG", "true").lower() == "true"

        # Default top-k chunks retrieved for a query.
        self.default_top_k: int = int(os.getenv("RAG_DEFAULT_TOP_K", "4"))

        # Minimum similarity score (0-100) for a chunk to be considered a hit.
        self.min_similarity: float = float(os.getenv("RAG_MIN_SIMILARITY", "12.0"))

        # Chunking parameters (token-aware, word-based approximation).
        self.chunk_size: int = int(os.getenv("RAG_CHUNK_SIZE", "256"))
        self.chunk_overlap: int = int(os.getenv("RAG_CHUNK_OVERLAP", "32"))

        # Storage root for knowledge documents and vector index.
        base = Path(__file__).resolve().parent.parent
        self.store_root: Path = Path(os.getenv("RAG_STORE_ROOT", str(base / "knowledge_store")))

        # Supported document extensions.
        self.supported_extensions: List[str] = [".pdf", ".docx", ".txt"]

    @property
    def documents_dir(self) -> Path:
        """Directory where uploaded knowledge documents are stored."""
        return self.store_root / "documents"

    @property
    def index_dir(self) -> Path:
        """Directory where the vector index (per-KB JSON) is stored."""
        return self.store_root / "index"

    def ensure_dirs(self) -> None:
        """Create the store directories if they do not exist."""
        self.documents_dir.mkdir(parents=True, exist_ok=True)
        self.index_dir.mkdir(parents=True, exist_ok=True)

    def kb_slug(self, name: str) -> str:
        """Normalize a knowledge base name into a stable slug."""
        return name.strip().lower().replace(" ", "_").replace("-", "_")

    def kb_slug_valid(self, slug: str) -> bool:
        """Return True when the slug is one of the supported knowledge bases."""
        return slug in self.knowledge_bases()

    def knowledge_bases(self) -> List[str]:
        """Return the supported knowledge base slugs."""
        return [
            "hr_policies",
            "employee_handbook",
            "job_descriptions",
            "interview_guidelines",
        ]

    def knowledge_base_labels(self) -> Dict[str, str]:
        """Return a human-readable label for each supported KB slug."""
        return {
            "hr_policies": "HR Policies",
            "employee_handbook": "Employee Handbook",
            "job_descriptions": "Job Descriptions",
            "interview_guidelines": "Interview Guidelines",
        }

    def to_dict(self) -> Dict[str, Any]:
        """Return a serializable snapshot for diagnostics/logging."""
        return {
            "enable_rag": self.enable_rag,
            "default_top_k": self.default_top_k,
            "min_similarity": self.min_similarity,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "store_root": str(self.store_root),
            "supported_extensions": self.supported_extensions,
            "knowledge_bases": self.knowledge_bases(),
        }


# Module-level singleton so the whole app shares one RAG configuration.
rag_config = RAGConfig()
