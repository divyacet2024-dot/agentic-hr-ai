import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.parser_agent import ResumeParserAgent


class ParserService:
    """Service for scanning a directory of resume files and extracting candidate data."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def parse_folder(self, folder_path: str | Path) -> List[Dict[str, Any]]:
        """Scan a folder for resumes, parse supported files, and return candidate dictionaries."""
        folder = Path(folder_path)
        if not folder.exists():
            raise FileNotFoundError(f"Folder not found: {folder}")
        if not folder.is_dir():
            raise NotADirectoryError(f"Not a directory: {folder}")

        parsed_candidates: List[Dict[str, Any]] = []
        for resume_path in self._iter_resume_files(folder):
            try:
                parsed_candidate = self._parse_resume_file(resume_path)
                if parsed_candidate:
                    parsed_candidates.append(parsed_candidate)
            except (FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
                self.logger.exception("Failed to parse resume %s: %s", resume_path, exc)
                continue

        return parsed_candidates

    def _iter_resume_files(self, folder: Path) -> List[Path]:
        """Return supported resume files from the folder and its subfolders."""
        supported_suffixes = {".pdf", ".docx"}
        resume_files: List[Path] = []

        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in supported_suffixes:
                resume_files.append(path)

        return sorted(resume_files)

    def _parse_resume_file(self, resume_path: Path) -> Optional[Dict[str, Any]]:
        """Parse a single resume file using ResumeParserAgent."""
        try:
            parser = ResumeParserAgent(str(resume_path))
            parsed_data = parser.parse_resume()
            if not parsed_data:
                return None
            return parsed_data
        except (FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
            self.logger.exception("Unable to parse %s: %s", resume_path, exc)
            raise
