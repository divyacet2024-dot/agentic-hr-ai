from __future__ import annotations

import asyncio
import logging
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.parser_agent import ResumeParserAgent
from agents.hr_requirement_agent import HRRequirementAgent
from agents.matching_agent import MatchingAgent
from agents.ranking_agent import RankingAgent
from agents.semantic_ranking_agent import SemanticRankingAgent
from agents.evaluation_agent import EvaluationAgent
from agents.excel_agent import ExcelAgent
from agents.scheduler_agent import SchedulerAgent
from agents.notification_agent import NotificationAgent
from config import ai_scoring_config
from memory.agent_memory import AgentMemory, AgentMemoryRecord, AgentStatus
from memory.workflow_state import WorkflowState, WorkflowStatus


class StepStatus(Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    RETRY = "RETRY"
    SKIPPED = "SKIPPED"


@dataclass
class WorkflowStepResult:
    name: str
    status: StepStatus
    attempts: int = 0
    error: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowExecutionSummary:
    steps: List[WorkflowStepResult] = field(default_factory=list)
    overall_status: StepStatus = StepStatus.FAILED
    state: Dict[str, Any] = field(default_factory=dict)


StepHandler = Callable[[Dict[str, Any]], Dict[str, Any]]


class AgentOrchestrator:
    """Coordinates existing agents in a sequential workflow."""

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        retry_policy: Optional[Dict[str, int]] = None,
        security_handler: Optional[StepHandler] = None,
        privacy_handler: Optional[StepHandler] = None,
        parser_handler: Optional[StepHandler] = None,
        requirement_handler: Optional[StepHandler] = None,
        evaluation_handler: Optional[StepHandler] = None,
        matching_handler: Optional[StepHandler] = None,
        ranking_handler: Optional[StepHandler] = None,
        excel_handler: Optional[StepHandler] = None,
        scheduler_handler: Optional[StepHandler] = None,
        notification_handler: Optional[StepHandler] = None,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.retry_policy = retry_policy or {
            "security_agent": 1,
            "privacy_agent": 1,
            "resume_parser_agent": 1,
            "requirement_agent": 1,
            "evaluation_agent": 2,
            "matching_agent": 1,
            "ranking_agent": 1,
            "semantic_ranking_agent": 1,
            "excel_agent": 1,
            "scheduler_agent": 1,
            "notification_agent": 1,
        }

        self.step_order = [
            "security_agent",
            "privacy_agent",
            "resume_parser_agent",
            "requirement_agent",
            "evaluation_agent",
            "matching_agent",
            "ranking_agent",
            "semantic_ranking_agent",
            "excel_agent",
            "scheduler_agent",
            "notification_agent",
        ]

        self.step_handlers: Dict[str, StepHandler] = {
            "security_agent": security_handler or self._run_security_agent,
            "privacy_agent": privacy_handler or self._run_privacy_agent,
            "resume_parser_agent": parser_handler or self._run_resume_parser_agent,
            "requirement_agent": requirement_handler or self._run_requirement_agent,
            "evaluation_agent": evaluation_handler or self._run_evaluation_agent,
            "matching_agent": matching_handler or self._run_matching_agent,
            "ranking_agent": ranking_handler or self._run_ranking_agent,
            "semantic_ranking_agent": self._run_semantic_ranking_agent,
            "excel_agent": excel_handler or self._run_excel_agent,
            "scheduler_agent": scheduler_handler or self._run_scheduler_agent,
            "notification_agent": notification_handler or self._run_notification_agent,
        }

        self.memory = AgentMemory()
        self.workflow_state: Optional[WorkflowState] = None

    def run_workflow(self, payload: Dict[str, Any]) -> WorkflowExecutionSummary:
        """Execute the configured agent workflow and return a summary."""
        workflow_id = str(uuid.uuid4())
        summary = WorkflowExecutionSummary(overall_status=StepStatus.SUCCESS)
        self.workflow_state = WorkflowState(workflow_id=workflow_id)
        self.workflow_state.set_pending_steps(self.step_order)
        self.workflow_state.details["payload"] = payload.copy()

        self.logger.info("Starting workflow %s", workflow_id)

        non_fatal_steps = {"excel_agent", "scheduler_agent", "notification_agent"}
        for step_name in self.step_order:
            self.workflow_state.start_step(step_name)
            handler = self.step_handlers.get(step_name)
            if handler is None:
                result = WorkflowStepResult(name=step_name, status=StepStatus.SKIPPED, attempts=0)
                self.workflow_state.skip_step(step_name)
                summary.steps.append(result)
                self.logger.info("Step skipped: %s", step_name)
                continue

            result = self._execute_step(step_name, handler, payload, workflow_id)
            summary.steps.append(result)
            self.workflow_state.details[step_name] = result.details

            if result.status == StepStatus.SUCCESS:
                self.workflow_state.complete_step(step_name)
            elif result.status == StepStatus.SKIPPED:
                self.workflow_state.skip_step(step_name)
            else:
                if step_name in non_fatal_steps:
                    self.logger.warning("Non-fatal workflow step %s failed but workflow will continue.", step_name)
                    if step_name not in self.workflow_state.failed_steps:
                        self.workflow_state.failed_steps.append(step_name)
                    self.workflow_state.current_step = None
                    continue
                self.workflow_state.fail_step(step_name)
                self.logger.warning("Workflow step %s failed after %s attempts.", step_name, result.attempts)
                summary.overall_status = StepStatus.FAILED
                break

        if summary.overall_status != StepStatus.FAILED:
            summary.overall_status = StepStatus.SUCCESS
            self.workflow_state.set_success()

        summary.state = self.workflow_state.get_summary()
        self.logger.info(
            "Workflow %s completed with status %s. completed=%s pending=%s failed=%s",
            workflow_id,
            summary.overall_status.value,
            self.workflow_state.completed_steps,
            self.workflow_state.pending_steps,
            self.workflow_state.failed_steps,
        )
        return summary

    def _execute_step(self, step_name: str, handler: StepHandler, payload: Dict[str, Any], workflow_id: str) -> WorkflowStepResult:
        max_attempts = self.retry_policy.get(step_name, 1)
        attempts = 0
        last_error: Optional[str] = None

        while attempts < max_attempts:
            attempts += 1
            start_time = time.time()
            start_dt = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(start_time))
            try:
                self.logger.info("Starting workflow step %s (attempt %s)", step_name, attempts)
                step_output = handler(payload)
                end_time = time.time()
                end_dt = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(end_time))
                status = step_output.get("status", StepStatus.SUCCESS)
                if isinstance(status, StepStatus):
                    status_enum = status
                else:
                    status_enum = StepStatus(status) if isinstance(status, str) else StepStatus.SUCCESS

                self.memory.record_step(
                    workflow_id=workflow_id,
                    agent_name=step_name,
                    status=AgentStatus(status_enum.value),
                    start_time=datetime.fromisoformat(start_dt),
                    end_time=datetime.fromisoformat(end_dt),
                    reason=str(step_output.get("reason", "")) if step_output.get("reason") else None,
                    details=step_output,
                )
                self.logger.info(
                    "Completed step %s with status %s in %s ms",
                    step_name,
                    status_enum.value,
                    int((end_time - start_time) * 1000),
                )
                return WorkflowStepResult(
                    name=step_name,
                    status=status_enum,
                    attempts=attempts,
                    details=step_output,
                )
            except Exception as exc:
                end_time = time.time()
                end_dt = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(end_time))
                last_error = str(exc)
                self.logger.exception("Workflow step %s failed on attempt %s: %s", step_name, attempts, exc)
                self.memory.record_step(
                    workflow_id=workflow_id,
                    agent_name=step_name,
                    status=AgentStatus.FAILED,
                    start_time=datetime.fromisoformat(start_dt),
                    end_time=datetime.fromisoformat(end_dt),
                    reason=last_error,
                    details={"attempt": attempts},
                )
                if attempts < max_attempts:
                    self.logger.info("Retrying step %s (attempt %s of %s)", step_name, attempts + 1, max_attempts)
                    continue
                return WorkflowStepResult(
                    name=step_name,
                    status=StepStatus.FAILED,
                    attempts=attempts,
                    error=last_error,
                )

        return WorkflowStepResult(name=step_name, status=StepStatus.FAILED, attempts=attempts, error=last_error)

    def _run_security_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Placeholder security agent step. Currently skipped until a dedicated implementation is wired."""
        return {"status": StepStatus.SKIPPED, "reason": "Security agent step is not configured."}

    def _run_privacy_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Placeholder privacy agent step. Currently skipped until a dedicated implementation is wired."""
        return {"status": StepStatus.SKIPPED, "reason": "Privacy agent step is not configured."}

    def _run_resume_parser_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        resume_paths = payload.get("resume_paths") or []
        if not resume_paths:
            return {"status": StepStatus.SKIPPED, "reason": "No resume paths provided."}

        parsed_candidates: List[Dict[str, Any]] = []
        for raw_path in resume_paths:
            path = Path(raw_path)
            parser = ResumeParserAgent(str(path))
            parsed = parser.parse_resume()
            parsed_candidates.append(parsed)

        return {"status": StepStatus.SUCCESS, "parsed_candidates": parsed_candidates}

    def _run_requirement_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        requirements = payload.get("requirements")
        if not isinstance(requirements, dict):
            return {"status": StepStatus.SKIPPED, "reason": "No requirements provided."}

        agent = HRRequirementAgent()
        parsed_requirements = agent.parse_requirements(requirements)
        return {"status": StepStatus.SUCCESS, "requirements": parsed_requirements}

    def _run_evaluation_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        candidate_data = payload.get("candidate_data")
        job_requirements = payload.get("requirements")
        if not isinstance(candidate_data, dict) or not isinstance(job_requirements, dict):
            return {"status": StepStatus.SKIPPED, "reason": "Missing candidate_data or requirements for evaluation."}

        agent = EvaluationAgent(
            logger=self.logger,
            memory=self.memory,
            workflow_id=self.workflow_state.workflow_id if self.workflow_state else "unknown",
        )
        evaluation = agent.evaluate(candidate_data, job_requirements)
        return {"status": StepStatus.SUCCESS, "evaluation": evaluation}

    def _run_matching_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        candidates = payload.get("parsed_candidates") or []
        requirements = payload.get("requirements")
        if not candidates or not isinstance(requirements, dict):
            return {"status": StepStatus.SKIPPED, "reason": "Missing parsed candidates or requirements for matching."}

        matched: List[Dict[str, Any]] = []
        matcher = MatchingAgent(logger=self.logger)
        for candidate in candidates:
            match_result = matcher.match_candidate(candidate, requirements)
            match_result["email"] = candidate.get("email")
            match_result["phone"] = candidate.get("phone")
            match_result["education"] = candidate.get("education")
            match_result["experience"] = candidate.get("experience")
            match_result["projects"] = candidate.get("projects", [])
            match_result["raw_skills"] = candidate.get("skills", [])
            matched.append(match_result)

        payload["matched_candidates"] = matched
        return {"status": StepStatus.SUCCESS, "matched_candidates": matched}

    def _run_ranking_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        matched_candidates = payload.get("matched_candidates") or []
        if not matched_candidates:
            return {"status": StepStatus.SKIPPED, "reason": "No matched candidates to rank."}

        ranker = RankingAgent(logger=self.logger)
        ranked = ranker.rank_candidates(matched_candidates)
        payload["ranking_result"] = ranked
        payload["ranked_candidates"] = ranked.get("ranked_candidates", [])
        return {"status": StepStatus.SUCCESS, "ranked_candidates": ranked}

    def _run_semantic_ranking_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Run the AI semantic ranking pipeline (Phase 4) when enabled.

        When ENABLE_SEMANTIC_RANKING is false, this step is skipped so the
        workflow falls back to the legacy ranking_agent path.
        """
        if not ai_scoring_config.enable_semantic_ranking:
            return {"status": StepStatus.SKIPPED, "reason": "Semantic ranking is disabled (ENABLE_SEMANTIC_RANKING=false)."}

        parsed_candidates = payload.get("parsed_candidates") or []
        requirements = payload.get("requirements")
        if not parsed_candidates or not isinstance(requirements, dict):
            return {"status": StepStatus.SKIPPED, "reason": "Missing parsed candidates or requirements for semantic ranking."}

        try:
            agent = SemanticRankingAgent(logger=self.logger)
            ranked = agent.rank(parsed_candidates, requirements)
            payload["ranking_result"] = ranked
            payload["ranked_candidates"] = ranked.get("ranked_candidates", [])
            return {"status": StepStatus.SUCCESS, "ranked_candidates": ranked}
        except Exception as exc:
            self.logger.exception("Semantic ranking failed: %s", exc)
            return {"status": StepStatus.FAILED, "reason": str(exc), "details": exc}

    def _run_excel_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        ranking_result = payload.get("ranking_result") or {}
        ranked_candidates = ranking_result.get("ranked_candidates") or []

        if not ranked_candidates:
            return {"status": StepStatus.SKIPPED, "reason": "No ranked candidates available for Excel generation."}

        try:
            excel_agent = ExcelAgent(
                logger=self.logger,
                memory=self.memory,
                workflow_id=self.workflow_state.workflow_id if self.workflow_state else "unknown",
            )
            excel_path = excel_agent.generate_excel(ranked_candidates, payload.get("ranking_result", {}))
            payload["excel_path"] = excel_path
            return {"status": StepStatus.SUCCESS, "excel_path": excel_path}
        except Exception as exc:
            self.logger.exception("Excel generation failed: %s", exc)
            return {"status": StepStatus.FAILED, "reason": str(exc)}

    def _run_scheduler_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        ranked_candidates = payload.get("ranked_candidates") or []
        if not ranked_candidates:
            return {"status": StepStatus.SKIPPED, "reason": "No ranked candidates available for scheduling."}

        schedule_input = payload.get("schedule") or {}
        required_fields = [
            "interview_date",
            "interview_start_time",
            "interview_duration_minutes",
            "interview_mode",
            "interviewers",
            "max_interviews_per_interviewer",
            "meeting_platform",
        ]
        missing = [field for field in required_fields if field not in schedule_input]
        if missing:
            return {"status": StepStatus.SKIPPED, "reason": f"Missing schedule inputs: {', '.join(missing)}."}

        try:
            scheduler = SchedulerAgent(
                logger=self.logger,
                memory=self.memory,
                workflow_id=self.workflow_state.workflow_id if self.workflow_state else "unknown",
            )
            schedule = scheduler.schedule_interviews(
                candidates=ranked_candidates,
                interview_date=schedule_input["interview_date"],
                interview_start_time=schedule_input["interview_start_time"],
                interview_duration_minutes=schedule_input["interview_duration_minutes"],
                interview_mode=schedule_input["interview_mode"],
                interviewers=schedule_input["interviewers"],
                max_interviews_per_interviewer=schedule_input["max_interviews_per_interviewer"],
                meeting_platform=schedule_input["meeting_platform"],
            )
            payload["interview_schedule"] = schedule
            return {"status": StepStatus.SUCCESS, "interview_schedule": schedule}
        except Exception as exc:
            self.logger.exception("Interview scheduling failed: %s", exc)
            return {"status": StepStatus.FAILED, "reason": str(exc)}

    def _run_notification_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        interview_schedule = payload.get("interview_schedule") or []
        if not interview_schedule:
            return {"status": StepStatus.SKIPPED, "reason": "No interview schedule available for notifications."}

        try:
            notification_agent = NotificationAgent(
                logger=self.logger,
                memory=self.memory,
                workflow_id=self.workflow_state.workflow_id if self.workflow_state else "unknown",
            )
            notification_result = notification_agent.generate_notifications(interview_schedule)
            payload["notifications"] = notification_result.get("notifications", [])
            payload["hr_notification_summary"] = notification_result.get("hr_summary", {})
            return {"status": StepStatus.SUCCESS, "notifications": notification_result.get("notifications", []), "hr_summary": notification_result.get("hr_summary", {})}
        except Exception as exc:
            self.logger.exception("Notification generation failed: %s", exc)
            return {"status": StepStatus.FAILED, "reason": str(exc)}
