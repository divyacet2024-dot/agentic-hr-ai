import logging
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, status

from services.parser_service import ParserService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Resume Parser"])


@router.post("/parse-resumes", status_code=status.HTTP_200_OK)
def parse_resumes() -> Dict[str, Any]:
    """Parse all resumes from the uploaded resumes directory and return candidate results."""
    base_dir = Path(__file__).resolve().parent.parent
    resumes_dir = base_dir / "resumes" / "uploads"

    try:
        if not resumes_dir.exists() or not resumes_dir.is_dir():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resume directory not found.",
            )

        resume_files = list(resumes_dir.rglob("*"))
        if not any(path.is_file() for path in resume_files):
            return {
                "status": "error",
                "message": "No resumes found.",
            }

        service = ParserService(logger=logger)
        parsed_candidates = service.parse_folder(resumes_dir)

        if not parsed_candidates:
            return {
                "status": "error",
                "message": "No resumes found.",
            }

        return {
            "status": "success",
            "total_resumes": len(parsed_candidates),
            "parsed_candidates": parsed_candidates,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to parse resumes: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while parsing resumes.",
        ) from exc
