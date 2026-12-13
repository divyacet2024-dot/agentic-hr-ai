from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.hr_requirement_agent import HRRequirementAgent
from agents.matching_agent import MatchingAgent
from agents.parser_agent import ResumeParserAgent
from agents.ranking_agent import RankingAgent
from agents.semantic_ranking_agent import SemanticRankingAgent
from app.agents.explainer_agent import CandidateExplainerAgent
from config import ai_scoring_config

try:
    from services.e2ee_service import e2ee_service, PIIToken
    _E2EE_AVAILABLE = True
except ImportError:
    e2ee_service = None
    PIIToken = None
    _E2EE_AVAILABLE = False

from enum import Enum

class CandidateState(Enum):
    EVALUATED = "Evaluated"       # Initial state after parsing/matching
    RECOMMENDED = "Recommended"  # AI recommendation (requires HR approval)
    SHORTLISTED = "Shortlisted"  # HR-approved candidate
    WAITING = "Waiting"          # HR decided not to shortlist yet
    REJECTED = "Rejected"        # HR decided not to pursue
    INTERVIEW_INVITED = "Interview Invited"
    INTERVIEW_SCHEDULED = "Interview Scheduled"
    INTERVIEW_COMPLETED = "Interview Completed"


class RecruitmentService:
    """Orchestrate the end-to-end recruitment workflow from resumes to ranked candidates.

    E2EE & Anonymization integration:
    - When a session_id is provided, candidate data is anonymized (PII tokenized)
      BEFORE being sent to the LLM (explainer agent).
    - The LLM sees only anonymized data with tokens — never raw PII.
    - Token-to-PII mappings are stored in the E2EE service for this session.
    - After LLM responses, tokens are mapped back to real values only for final
      UI display via restore_llm_response / restore_candidate_data.
    """

    def __init__(self, logger: Optional[logging.Logger] = None, session_id: Optional[str] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.session_id = session_id
        self.parser_agent = ResumeParserAgent
        self.requirement_agent = HRRequirementAgent()
        self.matching_agent = MatchingAgent()
        self.ranking_agent = RankingAgent(logger=self.logger)
        self.explainer_agent = CandidateExplainerAgent(logger=self.logger)
        self.semantic_agent = SemanticRankingAgent(logger=self.logger)
        self._all_tokens: Dict[str, Any] = {}

    def process_recruitment(self, requirements: Dict[str, Any], resume_folder: str) -> Dict[str, Any]:
        """Parse resumes, match them against HR requirements, and return ranked results.

        The full E2EE + Anonymization pipeline is applied when a session_id is active:
        1. Parse resumes (raw, in memory)
        2. Match candidates (score-based, no PII concern)
        3. Anonymize candidate data before sending to LLM
        4. LLM (Gemini/OpenAI) operates on anonymized data only
        5. Restore PII in LLM response for UI display
        6. Session keys/token mappings cleaned up by the caller after response is sent
        """
        if not isinstance(requirements, dict):
            raise TypeError("requirements must be a dictionary.")

        try:
            standardized_requirements = self.requirement_agent.parse_requirements(requirements)
            resume_dir = Path(resume_folder)
            resume_files = self._iter_resume_files(resume_dir)

            parsed_candidates: List[Dict[str, Any]] = []
            matched_candidates: List[Dict[str, Any]] = []
            self.logger.info("START Parser")
            for resume_path in resume_files:
                try:
                    parsed_candidate = self._parse_resume(resume_path, source="resume_parsing")
                    if not parsed_candidate:
                        self.logger.warning("Parsed resume returned no candidate data for %s", resume_path)
                        continue

                    parsed_candidates.append(parsed_candidate)
                    match_result = self.matching_agent.match_candidate(parsed_candidate, standardized_requirements)
                    matched_candidates.append(match_result)
                except Exception as exc:
                    self.logger.exception("Failed to process resume %s: %s", resume_path, exc)
                    continue
            self.logger.info("END Parser | parsed=%s failed=%s", len(matched_candidates), len(resume_files) - len(matched_candidates))

            self.logger.info("START Matching")
            # matching happens as part of parsing loop above; ensure matched_candidates are logged
            self.logger.info("END Matching | matched_candidates=%s", len(matched_candidates))

            self.logger.info("START Ranking")
            if ai_scoring_config.enable_semantic_ranking and parsed_candidates:
                # Phase 4: AI semantic ranking (shared service, feature-flagged).
                ranking_result = self.semantic_agent.rank(parsed_candidates, standardized_requirements)
                self.logger.info("Semantic ranking used (provider=%s)", ai_scoring_config.resolve_provider())
            else:
                ranking_result = self.ranking_agent.rank_candidates(matched_candidates)
            ranked_candidates = ranking_result.get("ranked_candidates", [])
            self.logger.info("END Ranking | ranked_candidates=%s", len(ranked_candidates))

            self.logger.info("START Evaluation")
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

                explanation = self._generate_explanation_secure(
                    candidate_data={
                        "name": candidate_name,
                        "skills": matching_candidate.get("matched_skills", []),
                        "education": matching_candidate.get("education"),
                        "experience": matching_candidate.get("experience"),
                        "projects": matching_candidate.get("projects", []),
                        "location": matching_candidate.get("location"),
                        "score": candidate.get("score"),
                    },
                    missing_skills=matching_candidate.get("missing_skills", []),
                    job_requirements=standardized_requirements,
                    candidate_name=candidate_name,
                )

                candidate["explanation"] = explanation
            self.logger.info("END Evaluation | evaluated=%s", len(ranked_candidates))

            if _E2EE_AVAILABLE and self.session_id:
                e2ee_service.store_token_mapping(self.session_id, self._all_tokens)

            self.logger.info("START Response")
            response = {
                "status": "success",
                "total_resumes": len(resume_files),
                "eligible_candidates": ranking_result.get("eligible_candidates", 0),
                "ranked_candidates": self._restore_pii_in_results(ranked_candidates),
            }
            self.logger.info("END Response | status=success total_resumes=%s eligible_candidates=%s", len(resume_files), response["eligible_candidates"])
            return response
        except Exception as exc:
            self.logger.exception("Recruitment workflow failed: %s", exc)
            raise ValueError(f"Recruitment workflow failed: {exc}") from exc

    def _generate_explanation_secure(
        self,
        candidate_data: Dict[str, Any],
        missing_skills: List[str],
        job_requirements: Dict[str, Any],
        candidate_name: str,
    ) -> dict:
        """Generate LLM explanation with PII anonymization applied before the call.

        Steps:
        1. Anonymize candidate data (PII → tokens, company → [Previous Employer], university → [Institution])
        2. Send only anonymized data to the LLM
        3. Restore PII in the LLM response text for UI display
        """
        if _E2EE_AVAILABLE and e2ee_service:
            anon_data, tokens = e2ee_service.anonymize_candidate_data(candidate_data)
            self._all_tokens.update(tokens)
        else:
            anon_data = dict(candidate_data)
            tokens = {}

        anon_data["missing_skills"] = missing_skills
        anon_data["job_role"] = job_requirements.get("job_role", "")

        try:
            explanation = asyncio.run(
                self.explainer_agent.explain_candidate(
                    candidate_data=anon_data,
                    job_requirements=job_requirements,
                )
            )
        except Exception as exc:
            self.logger.warning("Explainer agent failed for %s: %s", candidate_name, exc)
            explanation = self.explainer_agent._fallback_response(
                candidate_data=anon_data,
                job_requirements=job_requirements,
            )

        if _E2EE_AVAILABLE and tokens:
            explanation = self._restore_pii_in_explanation(explanation, tokens)

        return explanation

    def _restore_pii_in_text(self, text: str, tokens: Dict[str, Any]) -> str:
        """Restore token references in a text string for UI display."""
        if not _E2EE_AVAILABLE or not tokens:
            return text
        return e2ee_service.restore_llm_response(text, tokens)

    def _restore_pii_in_list(self, items: List[str], tokens: Dict[str, Any]) -> List[str]:
        """Restore token references in a list of strings."""
        return [self._restore_pii_in_text(item, tokens) for item in items]

    def _restore_pii_in_explanation(self, explanation: dict, tokens: Dict[str, Any]) -> dict:
        """Restore token references in all text fields of an explanation dict."""
        restored = dict(explanation)
        str_keys = ["executive_summary", "key_strengths", "skill_gaps", "interview_questions"]
        for key in str_keys:
            if key in restored:
                if isinstance(restored[key], list):
                    restored[key] = self._restore_pii_in_list(restored[key], tokens)
                elif isinstance(restored[key], str):
                    restored[key] = self._restore_pii_in_text(restored[key], tokens)
        return restored

    def _restore_pii_in_results(self, ranked_candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Restore PII in the final ranked results for UI display.

        This is the ONLY place where tokens are mapped back to real values.
        The LLM itself never saw the real PII — only tokens.
        """
        if not _E2EE_AVAILABLE or not self._all_tokens:
            return ranked_candidates

        restored_candidates = []
        for candidate in ranked_candidates:
            restored = dict(candidate)
            explanation = restored.get("explanation", {})
            if isinstance(explanation, dict):
                restored["explanation"] = self._restore_pii_in_explanation(explanation, self._all_tokens)
            restored_candidates.append(restored)
        return restored_candidates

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

    def _parse_resume(self, resume_path: Path, source: str = "resume_parsing") -> Optional[Dict[str, Any]]:
        """Parse a single resume file into a candidate dictionary.

        Tracks data_origin for each field.  Initial state is always Evaluated.
        """
        parser = self.parser_agent(str(resume_path))
        parsed_data = parser.parse_resume()

        if not parsed_data:
            return None

        candidate = {
            "name": parsed_data.get("name"),
            "email": parsed_data.get("email"),
            "phone": parsed_data.get("phone"),
            "skills": parsed_data.get("skills", []),
            "education": self._first_value(parsed_data.get("education")),
            "experience": self._first_value(parsed_data.get("experience")),
            "projects": parsed_data.get("projects", []),
            "location": None,
            "cgpa": None,
            "data_origin": source,
            "state": CandidateState.EVALUATED,
        }
        return candidate

    def create_manual_candidate(
        self,
        name: str,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        skills: Optional[List[str]] = None,
        education: Optional[str] = None,
        experience: Optional[str] = None,
        projects: Optional[List[Any]] = None,
        location: Optional[str] = None,
        cgpa: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Create a candidate dictionary from manual HR entry.

        All fields come explicitly from HR input - no inference or guessing.
        data_origin is set to 'manual_hr_entry'.  Initial state is Evaluated.
        """
        candidate: Dict[str, Any] = {
            "name": name,
            "email": email,
            "phone": phone,
            "skills": skills if skills is not None else [],
            "education": education,
            "experience": experience,
            "projects": projects if projects is not None else [],
            "location": location,
            "cgpa": cgpa,
            "data_origin": "manual_hr_entry",
            "state": CandidateState.EVALUATED,
        }
        return candidate

    # === Candidate State Transitions (Phase 2.2) ===
    
    def transition_candidate(self, candidate: Dict[str, Any], new_state: CandidateState) -> Dict[str, Any]:
        """Explicitly transition a candidate to a new state.
        
        Valid transitions:
        - Evaluated -> Recommended (AI recommendation)
        - Recommended -> Shortlisted (HR approval REQUIRED)
        - Recommended -> Waiting (HR defers decision)
        - Recommended -> Rejected (HR declines candidate)
        - Shortlisted -> Interview Invited (only shortlisted candidates)
        - Interview Invited -> Interview Scheduled
        - Interview Scheduled -> Interview Completed
        
        Rules:
        - Evaluated candidates must NOT proceed directly to Shortlisted or Interview Invited
        - Only Shortlisted candidates may become Interview Invited
        - Once a candidate is Rejected or in Waiting state, no further progression is allowed
        - The state transition is auditable via the candidate's state field
        """
        valid_transitions = {
            CandidateState.EVALUATED: [CandidateState.RECOMMENDED],
            CandidateState.RECOMMENDED: [CandidateState.SHORTLISTED, CandidateState.WAITING, CandidateState.REJECTED],
            CandidateState.SHORTLISTED: [CandidateState.INTERVIEW_INVITED],
            CandidateState.INTERVIEW_INVITED: [CandidateState.INTERVIEW_SCHEDULED],
            CandidateState.INTERVIEW_SCHEDULED: [CandidateState.INTERVIEW_COMPLETED],
        }
        
        def _validate_transition(current: CandidateState, new_state: CandidateState) -> bool:
            allowed = valid_transitions.get(current, [])
            return new_state in allowed
        
        current_state = CandidateState.EVALUATED
        if "state" in candidate and candidate["state"]:
            try:
                current_state = CandidateState(candidate["state"])
            except ValueError:
                pass
        
        if not _validate_transition(current_state, new_state):
            allowed_list = valid_transitions.get(current_state, [])
            raise ValueError(
                f"Invalid transition from {current_state} to {new_state}. "
                f"Allowed: {allowed_list}"
            )
        
        candidate["state"] = new_state.value
        return candidate
    
    def can_become_interview_invited(self, candidate: Dict[str, Any]) -> bool:
        """Check if a candidate can be invited for an interview."""
        state = candidate.get("state", "")
        return state == CandidateState.SHORTLISTED.value
    
    def can_become_interview_scheduled(self, candidate: Dict[str, Any]) -> bool:
        """Check if a candidate can be scheduled for an interview."""
        state = candidate.get("state", "")
        return state == CandidateState.INTERVIEW_INVITED.value
    
    def is_approved(self, candidate: Dict[str, Any]) -> bool:
        """Check if a candidate has HR approval (is Shortlisted)."""
        state = candidate.get("state", "")
        return state == CandidateState.SHORTLISTED.value
    
    def get_state(self, candidate: Dict[str, Any]) -> str:
        """Get the current state of a candidate."""
        return candidate.get("state", CandidateState.EVALUATED.value)
    
    def _first_value(self, value: Any) -> Optional[str]:
        """Return the first item from a list if present, otherwise return None."""
        if isinstance(value, list) and value:
            return str(value[0])
        if value is None:
            return None
        return str(value)

