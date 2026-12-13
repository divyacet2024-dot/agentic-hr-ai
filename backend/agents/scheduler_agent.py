from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from memory.agent_memory import AgentStatus
from mcp.tools import schedule_interviews_tool


class SchedulerAgent:
    """Schedule interviews for shortlisted candidates while balancing interviewer workload.

    Phase 6: The scheduling logic is delegated to the Calendar MCP server via the
    `schedule_interviews_tool`. The agent keeps its public interface and memory
    tracking, but the external-service interaction is routed through the MCP layer
    (no duplicated slot-generation business logic here).
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        memory: Optional[Any] = None,
        workflow_id: str = "unknown",
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.memory = memory
        self.workflow_id = workflow_id

    def schedule_interviews(
        self,
        candidates: List[Dict[str, Any]],
        interview_date: str,
        interview_start_time: str,
        interview_duration_minutes: int,
        interview_mode: str,
        interviewers: List[str],
        max_interviews_per_interviewer: int,
        meeting_platform: str,
    ) -> List[Dict[str, Any]]:
        if not candidates:
            return []

        try:
            # Route scheduling through the Calendar MCP server (with fallback).
            result = schedule_interviews_tool(
                candidates=candidates,
                interview_date=interview_date,
                interview_start_time=interview_start_time,
                interview_duration_minutes=interview_duration_minutes,
                interviewers=interviewers,
                max_interviews_per_interviewer=max_interviews_per_interviewer,
            )

            if not result.get("success"):
                error = result.get("response", {}).get("error", "Unknown scheduling error")
                raise RuntimeError(error)

            schedule_data = result.get("data") or {}
            interviews = schedule_data.get("interviews", []) if isinstance(schedule_data, dict) else schedule_data

            # Enrich with meeting metadata (mode, link, duration) and record memory.
            schedule: List[Dict[str, Any]] = []
            for entry in interviews:
                entry = dict(entry)
                candidate = next(
                    (c for c in candidates if c.get("candidate_name") == entry.get("candidate_name")),
                    {},
                )
                entry["meeting_mode"] = interview_mode
                entry["meeting_link"] = self._generate_meeting_link(candidate, meeting_platform)
                if entry.get("duration") is None:
                    entry["duration"] = interview_duration_minutes
                schedule.append(entry)
                self._record_memory(candidate, entry, entry.get("status", "SCHEDULED"), entry.get("interviewer"))

            return schedule
        except Exception as exc:
            self.logger.exception("Interview scheduling failed: %s", exc)
            raise

    def _generate_meeting_link(self, candidate: Dict[str, Any], meeting_platform: str) -> str:
        candidate_name = candidate.get("candidate_name", "candidate").replace(" ", "_")
        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        return f"https://{meeting_platform.lower()}.example.com/meet/{candidate_name}-{timestamp}"

    def _record_memory(
        self,
        candidate: Dict[str, Any],
        slot: Optional[Dict[str, Any]],
        status: str,
        interviewer: Optional[str],
    ) -> None:
        if self.memory is None:
            return

        try:
            self.memory.record_step(
                workflow_id=self.workflow_id,
                agent_name="scheduler_agent",
                status=AgentStatus.SUCCESS if status == "SCHEDULED" else AgentStatus.SKIPPED,
                start_time=datetime.utcnow(),
                end_time=datetime.utcnow(),
                details={
                    "candidate_name": candidate.get("candidate_name", "Unknown"),
                    "status": status,
                    "interviewer": interviewer,
                    "slot": slot,
                },
            )
        except Exception:
            self.logger.warning("Unable to record SchedulerAgent execution in memory for %s.", candidate.get("candidate_name"))
