"""File Storage provider (fallback for the File Storage MCP server).

Implements the File Storage MCP tool contract using the local filesystem
resume upload directory. Single source of truth for the local file path.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List


class FileStorageProvider:
    """Local fallback for the File Storage MCP server (local filesystem resumes)."""

    def __init__(self, base_dir: Path = None) -> None:
        if base_dir is not None:
            self.base_dir = base_dir
        else:
            self.base_dir = Path(__file__).resolve().parent.parent.parent / "resumes" / "uploads"

    def list_resumes(self) -> Dict[str, Any]:
        supported = {".pdf", ".docx"}
        files: List[Dict[str, Any]] = []
        if self.base_dir.exists():
            for path in sorted(self.base_dir.rglob("*")):
                if path.is_file() and path.suffix.lower() in supported:
                    files.append({"name": path.name, "path": str(path), "size": path.stat().st_size})
        return {"files": files, "source": "fallback_file_storage"}

    def read_resume(self, path: str) -> Dict[str, Any]:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"error": "Resume not found", "path": path, "source": "fallback_file_storage"}
        return {"path": str(p), "name": p.name, "size": p.stat().st_size, "source": "fallback_file_storage"}

    def read_resume_text(self, path: str) -> Dict[str, Any]:
        """Read the raw text of a resume file (UTF-8, best-effort)."""
        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"error": "Resume not found", "path": path, "source": "fallback_file_storage"}
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
            return {"path": str(p), "text": text, "source": "fallback_file_storage"}
        except Exception as exc:
            return {"error": str(exc), "path": path, "source": "fallback_file_storage"}


# Module-level singleton for reuse.
file_storage_provider = FileStorageProvider()
