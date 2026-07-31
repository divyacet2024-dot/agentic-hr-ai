from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.hr_requirement_agent import HRRequirementAgent
from agents.matching_agent import MatchingAgent
from agents.parser_agent import ResumeParserAgent
from agents.ranking_agent import RankingAgent
from app.agents.explainer_agent import CandidateExplainerAgent


class RecruitmentService:
    """Orchestrate the end-to-end recruitment workflow from resumes to ranked candidates."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.parser_agent = ResumeParserAgent
        self.requirement_agent = HRRequirementAgent()
        self.matching_agent = MatchingAgent()
        self.ranking_agent = RankingAgent(logger=self.logger)
        self.explainer_agent = CandidateExplainerAgent(logger=self.logger)

    def process_recruitment(self, requirements: Dict[str, Any], resume_folder: str) -> Dict[str, Any]:
        """Parse resumes, match them against HR requirements, and return ranked results."""
        if not isinstance(requirements, dict):
            raise TypeError("requirements must be a dictionary.")

        try:
            standardized_requirements = self.requirement_agent.parse_requirements(requirements)
            resume_dir = Path(resume_folder)
            resume_files = self._iter_resume_files(resume_dir)

            matched_candidates: List[Dict[str, Any]] = []
            for resume_path in resume_files:
                try:
                    parsed_candidate = self._parse_resume(resume_path)
                    if not parsed_candidate:
                        continue

                    match_result = self.matching_agent.match_candidate(parsed_candidate, standardized_requirements)
                    matched_candidates.append(match_result)
                except (FileNotFoundError, ValueError, OSError, TypeError) as exc:
                    self.logger.exception("Failed to process resume %s: %s", resume_path, exc)
                    continue

            ranking_result = self.ranking_agent.rank_candidates(matched_candidates)
            ranked_candidates = ranking_result.get("ranked_candidates", [])

            for candidate in ranked_candidates:
                candidate_name = candidate.get("candidate_name")
                if not candidate_name:
                    continue
                matching_candidate = next(
                    (item for item in matched_candidates if item.get("candidate_name") == candidate_name),
                    None,
                )
                if not matching_candidate:
                    continue

                try:
                    explanation = asyncio.run(
                        self.explainer_agent.explain_candidate(
                            candidate_data={
                                "name": candidate_name,
                                "skills": matching_candidate.get("matched_skills", []),
                                "education": standardized_requirements.get("education"),
                                "experience": standardized_requirements.get("experience"),
                                "projects": matching_candidate.get("matched_skills", []),
                                "score": candidate.get("score"),
                            },
                            job_requirements=standardized_requirements,
                        )
                    )
                except Exception as exc:
                    self.logger.warning("Explainer agent failed for %s: %s", candidate_name, exc)
                    explanation = self.explainer_agent._fallback_response(
                        candidate_data={
                            "name": candidate_name,
                            "skills": matching_candidate.get("matched_skills", []),
                        },
                        job_requirements=standardized_requirements,
                    )

                candidate["explanation"] = explanation

            return {
                "status": "success",
                "total_resumes": len(resume_files),
                "eligible_candidates": ranking_result.get("eligible_candidates", 0),
                "ranked_candidates": ranked_candidates,
            }
        except Exception as exc:
            self.logger.exception("Recruitment workflow failed: %s", exc)
            raise ValueError(f"Recruitment workflow failed: {exc}") from exc

    def _iter_resume_files(self, folder: Path) -> List[Path]:
        """Return supported resume files from the provided folder."""
        if not folder.exists():
            raise FileNotFoundError(f"Resume folder not found: {folder}")
        if not folder.is_dir():
            raise NotADirectoryError(f"Not a directory: {folder}")

        supported_suffixes = {".pdf", ".docx"}
        resume_files: List[Path] = []
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in supported_suffixes:
                resume_files.append(path)
        return sorted(resume_files)

    def _parse_resume(self, resume_path: Path) -> Optional[Dict[str, Any]]:
        """Parse a single resume file into a candidate dictionary."""
        parser = self.parser_agent(str(resume_path))
        parsed_data = parser.parse_resume()

        if not parsed_data:
            return None

        candidate = {
            "name": parsed_data.get("name"),
            "skills": parsed_data.get("skills", []),
            "education": self._first_value(parsed_data.get("education")),
            "experience": self._first_value(parsed_data.get("experience")),
            "projects": parsed_data.get("projects", []),
            "location": None,
            "cgpa": None,
        }
        return candidate

    def _first_value(self, value: Any) -> Optional[str]:
        """Return the first item from a list if present, otherwise return None."""
        if isinstance(value, list) and value:
            return str(value[0])
        if value is None:
            return None
        return str(value)
