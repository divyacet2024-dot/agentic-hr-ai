"""AnswerGenerator for the Enterprise RAG Knowledge Base (Phase 7).

Generates an AI answer from retrieved chunks with citations.

Strategy:
1. LLM path (default): Uses the existing `AgenticOrchestrator` LLM path to
   synthesize a grounded answer from the retrieved chunks. Every answer
   includes a confidence score and citations (source + page number).
2. Extractive fallback: If the LLM is unavailable, returns the top retrieved
   chunks verbatim with citations, so the answer is always grounded in source.

Single responsibility (SOLID): answer synthesis ONLY. It has no knowledge of
parsing, chunking, embeddings, or retrieval.
"""
from __future__ import annotations

import logging
from typing import List, Optional

from rag.models import Citation, RAGAnswer, RetrievalHit


class AnswerGenerator:
    """Generate grounded answers with citations from retrieved chunks."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def generate(
        self,
        question: str,
        hits: List[RetrievalHit],
        knowledge_base: str,
    ) -> RAGAnswer:
        """Generate an answer from the retrieved hits.

        Args:
            question: The user's question.
            hits: Retrieved chunks (top-k).
            knowledge_base: The KB slug being queried.

        Returns:
            A RAGAnswer with answer, confidence, and citations.
        """
        if not hits:
            return RAGAnswer(
                answer="I could not find relevant information in this knowledge base to answer your question.",
                confidence=0.0,
                citations=[],
                hits=[],
                used_fallback=True,
                mode="extractive",
            )

        citations = self._build_citations(hits)
        confidence = self._compute_confidence(hits)

        # Try the LLM path first.
        llm_answer = self._generate_with_llm(question, hits, knowledge_base)
        if llm_answer:
            return RAGAnswer(
                answer=llm_answer,
                confidence=confidence,
                citations=citations,
                hits=hits,
                used_fallback=False,
                mode="llm",
            )

        # Extractive fallback: return the top hit verbatim.
        self.logger.info("LLM answer generation unavailable; using extractive fallback.")
        top = hits[0]
        return RAGAnswer(
            answer=top.chunk.text,
            confidence=confidence,
            citations=citations,
            hits=hits,
            used_fallback=True,
            mode="extractive",
        )

    # ------------------------------------------------------------------ #
    # LLM path                                                            #
    # ------------------------------------------------------------------ #

    def _generate_with_llm(
        self,
        question: str,
        hits: List[RetrievalHit],
        knowledge_base: str,
    ) -> Optional[str]:
        """Generate a grounded answer using the existing AgenticOrchestrator LLM path."""
        try:
            # Reuse the existing AgenticOrchestrator (single source of truth
            # for the LLM call) rather than duplicating the LLM integration.
            from agents.agentic_orchestrator import AgenticOrchestrator

            context = self._build_context(hits)
            prompt = (
                "You are an enterprise HR knowledge assistant. Answer the question "
                "using ONLY the provided context. Include the source document and "
                "page number when relevant. If the context does not contain the "
                "answer, say so.\n\n"
                f"Knowledge base: {knowledge_base}\n"
                f"Question: {question}\n\n"
                f"Context:\n{context}"
            )
            orchestrator = AgenticOrchestrator()
            # AgenticOrchestrator exposes a debate path; we reuse its model
            # connection by generating content against a plain prompt.
            if hasattr(orchestrator, "model"):
                response = orchestrator.model.generate_content(prompt)
                text = (response.text or "").strip()
                return text or None
            return None
        except Exception as exc:
            self.logger.warning("LLM answer generation failed: %s", exc)
            return None

    # ------------------------------------------------------------------ #
    # Helpers                                                             #
    # ------------------------------------------------------------------ #

    def _build_context(self, hits: List[RetrievalHit]) -> str:
        """Build a text context block from the hits."""
        blocks = []
        for i, hit in enumerate(hits, start=1):
            page = f" (page {hit.page_number})" if hit.page_number else ""
            blocks.append(
                f"[{i}] Source: {hit.source}{page}\n{hit.chunk.text}"
            )
        return "\n\n".join(blocks)

    def _build_citations(self, hits: List[RetrievalHit]) -> List[Citation]:
        """Build citation objects from the hits."""
        citations: List[Citation] = []
        seen = set()
        for hit in hits:
            key = (
                hit.document_id,
                hit.source,
                hit.page_number,
            )
            if key in seen:
                continue
            seen.add(key)
            citations.append(
                Citation(
                    document_id=hit.document_id,
                    source=hit.source,
                    page_number=hit.page_number,
                    score=hit.score,
                )
            )
        return citations

    def _compute_confidence(self, hits: List[RetrievalHit]) -> float:
        """Compute a confidence score from the top hit's similarity (0-100)."""
        if not hits:
            return 0.0
        top_score = hits[0].score
        # Clamp to [0, 100].
        return max(0.0, min(100.0, top_score))


# Module-level singleton for reuse.
answer_generator = AnswerGenerator()
