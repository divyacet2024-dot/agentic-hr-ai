"""Knowledge Base API endpoints (Phase 7 — Enterprise RAG Knowledge Base).

Additive router exposing the RAG pipeline:
  - POST /api/knowledge/documents   : upload + index a document
  - GET  /api/knowledge/documents   : list documents + indexing status
  - GET  /api/knowledge/bases       : list knowledge bases
  - POST /api/knowledge/query       : ask a question against a KB

These endpoints do NOT change any existing API contract; they are additive.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from rag.config import rag_config
from rag.knowledge_manager import knowledge_manager
from rag.rag_service import rag_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/knowledge", tags=["Knowledge Base"])


class KnowledgeQueryRequest(BaseModel):
    """Request payload for querying a knowledge base."""

    knowledge_base: str = Field(..., min_length=1)
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=None, ge=1, le=20)


@router.post("/documents", response_model=None)
async def upload_knowledge_document(
    knowledge_base: str,
    file: UploadFile = File(...),
):
    """Upload and index a document into a knowledge base.

    Accepts a multipart form with `knowledge_base` (slug) and `file`
    (.pdf/.docx/.txt). Returns the ingestion result and indexing status.
    """
    try:
        if not rag_config.kb_slug_valid(knowledge_base):
            return JSONResponse(
                status_code=400,
                content={
                    "status": "error",
                    "message": f"Unknown knowledge base: {knowledge_base}",
                    "supported": rag_config.knowledge_bases(),
                },
            )

        extension = Path(file.filename or "").suffix.lower()
        if extension not in rag_config.supported_extensions:
            return JSONResponse(
                status_code=400,
                content={
                    "status": "error",
                    "message": f"Unsupported document type '{extension}'. Supported: {rag_config.supported_extensions}",
                },
            )

        # Write the uploaded file to a temp location, then delegate to RAGService.
        rag_config.ensure_dirs()
        temp_dir = rag_config.store_root / "uploads"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_path = temp_dir / (file.filename or "upload.json")
        with temp_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        result = rag_service.ingest_document(knowledge_base, temp_path)

        # Clean up the temp file.
        try:
            temp_path.unlink(missing_ok=True)
        except Exception:
            pass

        return result

    except Exception as exc:
        logger.exception("Knowledge document upload failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "Document upload failed.", "details": str(exc)},
        )


@router.get("/documents", response_model=None)
async def list_knowledge_documents(knowledge_base: str):
    """List documents (with indexing status) for a knowledge base."""
    try:
        if not rag_config.kb_slug_valid(knowledge_base):
            return JSONResponse(
                status_code=400,
                content={"status": "error", "message": f"Unknown knowledge base: {knowledge_base}"},
            )
        documents = knowledge_manager.list_documents(knowledge_base)
        return {
            "status": "success",
            "knowledge_base": knowledge_base,
            "documents": [d.to_dict() for d in documents],
        }
    except Exception as exc:
        logger.exception("Knowledge document listing failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "Document listing failed.", "details": str(exc)},
        )


@router.get("/bases", response_model=None)
async def list_knowledge_bases():
    """List the configured knowledge bases with document counts."""
    try:
        return {
            "status": "success",
            "enabled": rag_config.enable_rag,
            "knowledge_bases": knowledge_manager.list_knowledge_bases(),
        }
    except Exception as exc:
        logger.exception("Knowledge base listing failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "Knowledge base listing failed.", "details": str(exc)},
        )


@router.post("/query", response_model=None)
async def query_knowledge_base(request: KnowledgeQueryRequest):
    """Ask a question against a knowledge base.

    Returns an answer with retrieved document source, page number (if
    available), and confidence score.
    """
    try:
        if not rag_config.enable_rag:
            return JSONResponse(
                status_code=503,
                content={"status": "error", "message": "RAG knowledge base is disabled."},
            )

        answer = rag_service.answer_question(
            knowledge_base=request.knowledge_base,
            question=request.question,
            top_k=request.top_k,
        )
        return {
            "status": "success",
            "knowledge_base": request.knowledge_base,
            "answer": answer.to_dict(),
        }
    except Exception as exc:
        logger.exception("Knowledge query failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "Knowledge query failed.", "details": str(exc)},
        )
