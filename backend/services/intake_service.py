"""Intake service for processing resumes from multiple channels."""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.parser_service import ParserService
from services.candidate_profile_ingestion_service import CandidateProfileIngestionService
from services.candidate_profile_repository import CandidateProfileRepository


class IntakeService:
    """Handles resume intake from careers page, bulk upload, and email."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.parser = ParserService()
        self.uploads_dir = Path(__file__).resolve().parent.parent / "resumes" / "uploads"
        self.uploads_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def resume_sha256(path: str | Path) -> str:
        digest = hashlib.sha256()
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def process_resume(self, file_path: str | Path, source: str = "careers_page",
                       job_id: Optional[str] = None, consent: bool = False) -> Dict[str, Any]:
        """Parse a single resume, deduplicate, and return structured data."""
        path = Path(file_path)
        digest = self.resume_sha256(path)

        # Parse resume
        parsed = self.parser._parse_resume_file(path, source)

        # Compute match score if job_id provided
        match_score = None
        match_details = None
        if job_id and parsed.get("resume_extraction_status") == "parsed":
            # Basic skill matching
            skills = parsed.get("skills", [])
            # In production, load job from DB and compute proper match
            match_score = len(skills) * 10 if skills else 0
            match_details = {"skills_found": skills, "source": source}

        return {
            "digest": digest,
            "parsed": parsed,
            "source": source,
            "job_id": job_id,
            "consent": consent,
            "match_score": match_score,
            "match_details": match_details,
        }

    def save_uploaded_resume(self, file_bytes: bytes, filename: str, source: str = "careers_page") -> Path:
        """Save uploaded resume bytes to the uploads directory."""
        safe_name = "".join(c for c in filename if c.isalnum() or c in "._-")
        dest = self.uploads_dir / safe_name
        # Avoid collisions
        counter = 1
        original = dest
        while dest.exists():
            stem = original.stem
            suffix = original.suffix
            dest = self.uploads_dir / f"{stem}_{counter}{suffix}"
            counter += 1
        dest.write_bytes(file_bytes)
        return dest

    def screen_job_applicants(self, job_id: str, headcount: int, applicants: List[Dict[str, Any]],
                               talent_pool: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Screen job applicants first; if fewer than headcount qualify, search wider pool."""
        # Sort applicants by match score descending
        qualified = sorted(
            [a for a in applicants if (a.get("match_score") or 0) >= 50],
            key=lambda x: x.get("match_score", 0),
            reverse=True,
        )

        result = qualified[:headcount]

        # If not enough qualified, search wider talent pool
        if len(result) < headcount:
            remaining = headcount - len(result)
            pool_qualified = sorted(
                [p for p in talent_pool if (p.get("match_score") or 0) >= 50 and p not in result],
                key=lambda x: x.get("match_score", 0),
                reverse=True,
            )
            result.extend(pool_qualified[:remaining])

        return result
