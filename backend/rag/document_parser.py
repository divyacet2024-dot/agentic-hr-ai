"""DocumentParser for the Enterprise RAG Knowledge Base (Phase 7).

Extracts plain text from supported document types (PDF, DOCX, TXT).

For PDF and DOCX the parser reuses the extraction logic already present in
`agents.parser_agent.ResumeParserAgent` (the single source of truth for PDF /
DOCX text extraction) rather than duplicating it. TXT is read directly.

Single responsibility (SOLID): this module ONLY turns a file into plain text.
It has no knowledge of chunking, embeddings, or retrieval.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


class DocumentParser:
    """Parse a knowledge document file into plain text with page info."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def extract_text(self, file_path: str | Path) -> Tuple[str, int]:
        """Extract text and page count from a PDF/DOCX/TXT file.

        Returns:
            (plain_text, page_count)
        The page_count is best-effort (PDF page count; 0 for DOCX/TXT).
        """
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Document not found: {path}")

        suffix = path.suffix.lower()
        if suffix == ".pdf":
            return self._extract_pdf(path)
        if suffix == ".docx":
            return self._extract_docx(path)
        if suffix == ".txt":
            return self._extract_txt(path)
        raise ValueError(f"Unsupported document type: {suffix}")

    def _extract_pdf(self, path: Path) -> Tuple[str, int]:
        """Extract text from a PDF by reusing ResumeParserAgent's PDF logic."""
        text = ""
        page_count = 0
        try:
            # Reuse the existing parser agent to get extracted text (single
            # source of truth for PDF parsing). It sets self.text after a call.
            from agents.parser_agent import ResumeParserAgent

            parser = ResumeParserAgent(str(path))
            # Call the internal extraction so we get the raw text (not the
            # resume-specific structured fields).
            parser._extract_text()
            text = parser.text or ""
            page_count = self._count_pdf_pages(path)
        except Exception as exc:
            self.logger.warning("PDF extraction via ResumeParserAgent failed for %s: %s", path, exc)
            text = self._extract_pdf_fallback(path)
            page_count = self._count_pdf_pages(path)
        return text, page_count

    def _extract_pdf_fallback(self, path: Path) -> str:
        """Best-effort raw PDF text extraction fallback."""
        try:
            with path.open("rb") as handle:
                raw = handle.read()
            return raw.decode("utf-8", errors="ignore")
        except Exception as exc:
            self.logger.warning("PDF fallback extraction failed for %s: %s", path, exc)
            return ""

    def _count_pdf_pages(self, path: Path) -> int:
        """Count PDF pages using pdfplumber when available."""
        try:
            import pdfplumber

            with pdfplumber.open(str(path)) as pdf:
                return len(pdf.pages)
        except Exception:
            return 0

    def _extract_docx(self, path: Path) -> Tuple[str, int]:
        """Extract text from a DOCX by reusing ResumeParserAgent's DOCX logic."""
        text = ""
        try:
            from agents.parser_agent import ResumeParserAgent

            parser = ResumeParserAgent(str(path))
            parser._extract_text()
            text = parser.text or ""
        except Exception as exc:
            self.logger.warning("DOCX extraction via ResumeParserAgent failed for %s: %s", path, exc)
            text = self._extract_docx_fallback(path)
        return text, 0

    def _extract_docx_fallback(self, path: Path) -> str:
        """Fallback DOCX extraction using python-docx directly."""
        try:
            from docx import Document

            document = Document(str(path))
            paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
            return "\n".join(paragraphs)
        except Exception as exc:
            self.logger.warning("DOCX fallback extraction failed for %s: %s", path, exc)
            return ""

    def _extract_txt(self, path: Path) -> Tuple[str, int]:
        """Read a plain-text file (UTF-8, best-effort)."""
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            self.logger.warning("TXT extraction failed for %s: %s", path, exc)
            text = ""
        return text, 0

    def normalize_text(self, text: str) -> str:
        """Normalize whitespace/newlines for consistent chunking."""
        if not text:
            return ""
        # Collapse 3+ newlines to a paragraph break and strip stray spaces.
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        return text.strip()


# Module-level singleton for reuse.
document_parser = DocumentParser()
