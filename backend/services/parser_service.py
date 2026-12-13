import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.parser_agent import ResumeParserAgent

EXTRACTION_STATUSES = {"parsed", "ocr_attempted", "failed", "manual_entry", "encrypted_unreadable"}
RESUME_SOURCES = {"uploaded_file", "manual_entry", "encrypted_unreadable"}


class ParserService:
    """Service for scanning a directory of resume files and extracting candidate data."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def parse_folder(
        self, folder_path: str | Path, source: str = "uploaded_file"
    ) -> List[Dict[str, Any]]:
        """Scan a folder for resumes, parse supported files, and return candidate dictionaries.

        Tracks resume_extraction_status and resume_source on each candidate.
        parse_folder() calls _parse_resume_file() exactly once per resume.
        """
        folder = Path(folder_path)
        if not folder.exists():
            raise FileNotFoundError(f"Folder not found: {folder}")
        if not folder.is_dir():
            raise NotADirectoryError(f"Not a directory: {folder}")

        if source not in {"uploaded_file", "manual_entry", "encrypted_unreadable"}:
            raise ValueError(
                f"Invalid resume_source: {source}. "
                f"Must be one of {{'uploaded_file', 'manual_entry', 'encrypted_unreadable'}}"
            )

        parsed_candidates: List[Dict[str, Any]] = []
        for resume_path in self._iter_resume_files(folder):
            try:
                # CALL _parse_resume_file() EXACTLY ONCE per resume
                parsed_candidate = self._parse_resume_file(resume_path, source)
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

    def _parse_resume_file(
        self, resume_path: Path, source: str = "uploaded_file"
    ) -> Optional[Dict[str, Any]]:
        """Parse a single resume file using ResumeParserAgent.

        Constructs and returns the candidate object. Does NOT return parsed_data
        before constructing the candidate.

        The returned candidate always contains:
        - name, email, phone, skills, education, projects, experience, cgpa
        - resume_extraction_status, resume_source, failure_reason
        """
        try:
            parser = ResumeParserAgent(str(resume_path))
            parsed_data = parser.parse_resume()

            # Determine extraction status:
            # - "parsed": resume was successfully parsed with a name field
            # - "failed": parsing completely failed or produced no usable data
            # NEVER claim "ocr_attempted" unless ResumeParserAgent actually
            # performs OCR. Since the service cannot reliably determine which
            # extraction path the parser used, we only mark "parsed" or "failed".
            if parsed_data and parsed_data.get("name"):
                status = "parsed"
                failure_reason = None
            else:
                status = "failed"
                failure_reason = self._get_failure_reason(parser)

            candidate: Dict[str, Any] = {
                "name": parsed_data.get("name") if parsed_data else None,
                "email": parsed_data.get("email") if parsed_data else None,
                "phone": parsed_data.get("phone") if parsed_data else None,
                "skills": parsed_data.get("skills", []) if parsed_data else [],
                "education": parsed_data.get("education") if parsed_data else [],
                "projects": parsed_data.get("projects", []) if parsed_data else [],
                "experience": parsed_data.get("experience") if parsed_data else [],
                "cgpa": parsed_data.get("cgpa") if parsed_data else None,
                "resume_extraction_status": status,
                "resume_source": source,
                "failure_reason": failure_reason,
            }
            return candidate

        except (FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
            self.logger.error("Unable to parse an uploaded resume.")
            # Return a failed candidate entry - preserve failure status
            return {
                "name": None,
                "email": None,
                "phone": None,
                "skills": [],
                "education": [],
                "projects": [],
                "experience": [],
                "cgpa": None,
                "resume_extraction_status": "failed",
                "resume_source": source,
                "failure_reason": str(exc),
            }

    def _get_failure_reason(self, parser) -> Optional[str]:
        """Extract a descriptive failure reason from the parser.

        Returns None if the resume was successfully parsed with a name.
        """
        # Primary success criterion: parsed data has a name field
        parsed = parser.parse_resume()
        if parsed.get("name"):
            return None

        reasons: List[str] = []

        if not parser.file_path.exists():
            return "File not found"

        suffix = parser.file_path.suffix.lower()
        if suffix not in {".pdf", ".docx"}:
            return "Unsupported file format. Please provide a PDF or DOCX resume."

        # If no text was extracted at all
        if not parser.text:
            return "No text could be extracted from the resume"

        # Text was extracted but name was not found in parsed data
        if not parsed.get("name"):
            return "Resume name not found in extracted text"

        # Text and name found but other fields missing
        return "Resume parsed incompletely"