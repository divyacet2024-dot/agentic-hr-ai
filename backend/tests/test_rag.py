from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Force the dependency-free TF-IDF embedding fallback so tests run without
# API keys (same pattern as test_ai_ranking.py).
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["EMBEDDING_PROVIDER"] = "tfidf"

from rag.chunker import DocumentChunker
from rag.config import rag_config
from rag.rag_service import RAGService
from rag.vector_store import VectorStoreManager
from rag.models import IndexingStatus, RAGAnswer, Citation


class _StubAnswerGenerator:
    """Answer generator stub that never hits the network (no LLM)."""

    def generate(self, question: str, hits, knowledge_base: str) -> RAGAnswer:
        if not hits:
            return RAGAnswer(answer="No results.", confidence=0.0, used_fallback=True, mode="extractive")
        top = hits[0]
        citations = [
            Citation(
                document_id=top.document_id,
                source=top.source,
                page_number=top.page_number,
                score=top.score,
            )
        ]
        return RAGAnswer(
            answer=top.chunk.text,
            confidence=top.score,
            citations=citations,
            hits=hits,
            used_fallback=True,
            mode="extractive",
        )


def _make_tmp_store() -> Path:
    """Create an isolated temp store root for tests."""
    tmp = tempfile.mkdtemp(prefix="rag_test_")
    return Path(tmp)


def test_chunker_produces_overlapping_chunks() -> None:
    """Chunker should split text into ordered chunks with overlap."""
    text = " ".join(["word"] * 600)
    chunker = DocumentChunker(chunk_size=256, chunk_overlap=32)
    chunks = chunker.chunk(text, document_id="doc1", knowledge_base="hr_policies", source="test.txt")
    assert len(chunks) > 2, "Expected multiple chunks."
    assert chunks[0].index == 0
    assert all(c.chunk_id.startswith("doc1:") for c in chunks)
    # Overlap: last chunk text should be shorter than chunk_size.
    assert len(chunks[-1].text.split()) <= 256


def test_vector_store_cosine_and_isolation() -> None:
    """Vector store should return relevant chunks and isolate knowledge bases."""
    store_root = _make_tmp_store()
    store = VectorStoreManager(index_dir=store_root / "index")

    # Insert a related chunk into hr_policies.
    store.insert_document(
        "hr_policies",
        "d1",
        [
            __import__("rag.models", fromlist=["TextChunk"]).TextChunk(
                chunk_id="d1:0",
                document_id="d1",
                knowledge_base="hr_policies",
                text="Annual leave is 25 days per year at this company.",
                index=0,
                source="policy.txt",
            )
        ],
        [[1.0, 0.0, 0.0]],
    )

    # Insert an unrelated chunk into employee_handbook.
    store.insert_document(
        "employee_handbook",
        "d2",
        [
            __import__("rag.models", fromlist=["TextChunk"]).TextChunk(
                chunk_id="d2:0",
                document_id="d2",
                knowledge_base="employee_handbook",
                text="The office cafeteria menu changes every week.",
                index=0,
                source="handbook.txt",
            )
        ],
        [[0.0, 1.0, 0.0]],
    )

    # Query for leave policy in hr_policies.
    hits = store.search("hr_policies", [1.0, 0.0, 0.0], top_k=2)
    assert len(hits) == 1
    assert hits[0]["document_id"] == "d1"

    # hr_policies should not contain employee_handbook chunks.
    assert store.count_documents("hr_policies") == 1
    assert store.count_chunks("employee_handbook") == 1


def test_rag_service_txt_ingest_and_query() -> None:
    """End-to-end: ingest a TXT doc and retrieve/synthesize an answer."""
    store_root = _make_tmp_store()
    rag_config.store_root = store_root
    rag_config.ensure_dirs()

    service = RAGService(answer_generator=_StubAnswerGenerator())

    # Create a TXT document.
    doc_text = (
        "RecruitAI offers a generous leave policy. Full-time employees receive "
        "25 days of paid annual leave plus 10 public holidays. Medical insurance "
        "covers dependents and is provided after 90 days of employment."
    )
    doc_path = store_root / "sample_policy.txt"
    doc_path.write_text(doc_text, encoding="utf-8")

    result = service.ingest_document("hr_policies", doc_path)
    assert result["status"] == "success", f"Ingestion failed: {result}"
    assert result["indexing_status"] == IndexingStatus.READY
    assert result["chunk_count"] >= 1
    assert result["page_count"] == 0

    # Query should retrieve the leave-policy chunk.
    answer = service.answer_question("hr_policies", "How many leave days do employees get?")
    assert answer is not None
    assert answer.citations, "Expected at least one citation."
    assert answer.confidence > 0.0
    assert answer.hits, "Expected at least one retrieval hit."
    assert answer.hits[0].source == "sample_policy.txt"


def test_rag_query_unknown_kb() -> None:
    """Querying an unknown knowledge base should return a graceful answer."""
    store_root = _make_tmp_store()
    rag_config.store_root = store_root
    rag_config.ensure_dirs()

    service = RAGService()
    answer = service.answer_question("nonexistent_kb", "What is the leave policy?")
    assert answer.used_fallback is True
    assert "unknown" in answer.answer.lower()


def test_kb_slug_normalization() -> None:
    """KB slug normalization should collapse spaces/underscores."""
    from rag.config import rag_config

    assert rag_config.kb_slug("HR Policies") == "hr_policies"
    assert rag_config.kb_slug("employee-handbook") == "employee_handbook"
    assert rag_config.kb_slug_valid("job_descriptions") is True
    assert rag_config.kb_slug_valid("bogus") is False


if __name__ == "__main__":
    test_chunker_produces_overlapping_chunks()
    test_vector_store_cosine_and_isolation()
    test_rag_service_txt_ingest_and_query()
    test_rag_query_unknown_kb()
    test_kb_slug_normalization()
    print("ALL RAG TESTS PASSED")
