from __future__ import annotations

import logging
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from memory.agent_memory import AgentStatus


class SchedulerAgent:
    """Schedule interviews for shortlisted candidates while balancing interviewer workload."""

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
            slots = self._generate_slots(
                interview_date,
                interview_start_time,
                interview_duration_minutes,
                len(candidates),
                interviewers,
                max_interviews_per_interviewer,
            )

            interviewer_load = {interviewer: 0 for interviewer in interviewers}
            schedule: List[Dict[str, Any]] = []
            slot_index = 0

            for candidate in candidates:
                if slot_index >= len(slots):
                    schedule.append(
                        self._build_waitlist_entry(candidate, interview_mode, meeting_platform)
                    )
                    self._record_memory(candidate, None, "WAITLIST", None)
                    continue

                interviewer = self._select_interviewer(interviewer_load)
                slot = slots[slot_index]
                interview_time = slot["time"]
                assigned = {
                    "candidate_name": candidate.get("candidate_name", "Unknown"),
                    "email": candidate.get("email"),
                    "date": interview_date,
                    "time": interview_time,
                    "interviewer": interviewer,
                    "meeting_mode": interview_mode,
                    "meeting_link": self._generate_meeting_link(candidate, meeting_platform),
                    "duration": interview_duration_minutes,
                    "status": "SCHEDULED",
                }
                schedule.append(assigned)
                interviewer_load[interviewer] += 1
                slot_index += 1
                self._record_memory(candidate, slot, "SCHEDULED", interviewer)

            return schedule
        except Exception as exc:
            self.logger.exception("Interview scheduling failed: %s", exc)
            raise

    def _generate_slots(
        self,
        interview_date: str,
        interview_start_time: str,
        duration_minutes: int,
        candidate_count: int,
        interviewers: List[str],
        max_per_interviewer: int,
    ) -> List[Dict[str, Any]]:
        try:
            start_dt = datetime.fromisoformat(f"{interview_date}T{interview_start_time}")
        except ValueError as exc:
            raise ValueError("Invalid interview date or start time format. Use ISO date and HH:MM format.") from exc

        total_slots = min(candidate_count, len(interviewers) * max_per_interviewer)
        slots: List[Dict[str, Any]] = []

        for index in range(total_slots):
            slot_time = start_dt + timedelta(minutes=duration_minutes * index)
            slots.append(
                {
                    "slot_number": index + 1,
                    "time": slot_time.strftime("%H:%M"),
                    "datetime": slot_time,
                }
            )

        return slots

    def _select_interviewer(self, interviewer_load: Dict[str, int]) -> str:
        sorted_interviewers = sorted(interviewer_load.items(), key=lambda item: (item[1], item[0]))
        return sorted_interviewers[0][0]

    def _generate_meeting_link(self, candidate: Dict[str, Any], meeting_platform: str) -> str:
        candidate_name = candidate.get("candidate_name", "candidate").replace(" ", "_")
        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        return f"https://{meeting_platform.lower()}.example.com/meet/{candidate_name}-{timestamp}"

    def _build_waitlist_entry(self, candidate: Dict[str, Any], interview_mode: str, meeting_platform: str) -> Dict[str, Any]:
        return {
            "candidate_name": candidate.get("candidate_name", "Unknown"),
            "email": candidate.get("email"),
            "date": None,
            "time": None,
            "interviewer": None,
            "meeting_mode": interview_mode,
            "meeting_link": None,
            "duration": None,
            "status": "WAITLIST",
        }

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
