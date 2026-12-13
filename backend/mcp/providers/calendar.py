"""Calendar provider (fallback for the Calendar MCP server).

Implements the same tool contract as the Calendar MCP server: interview slot
scheduling with interviewer workload balancing. This is the single source of
truth for the local fallback path.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional


class CalendarProvider:
    """Local fallback for the Calendar MCP server (interview slot scheduling)."""

    def schedule_interviews(
        self,
        candidates: List[Dict[str, Any]],
        interview_date: str,
        interview_start_time: str,
        interview_duration_minutes: int = 60,
        interviewers: Optional[List[str]] = None,
        max_per_interviewer: int = 5,
    ) -> Dict[str, Any]:
        interviewers = interviewers or ["Hiring Manager"]
        try:
            start_dt = datetime.fromisoformat(f"{interview_date}T{interview_start_time}")
        except ValueError as exc:
            raise ValueError(f"Invalid interview date/time: {interview_date} {interview_start_time}") from exc

        schedule: List[Dict[str, Any]] = []
        interviewer_load: Dict[str, int] = {i: 0 for i in interviewers}
        slot_index = 0

        for candidate in candidates:
            if slot_index >= len(interviewers) * max_per_interviewer:
                schedule.append(
                    {
                        "candidate_name": candidate.get("candidate_name", "Unknown"),
                        "email": candidate.get("email"),
                        "date": interview_date,
                        "time": None,
                        "interviewer": None,
                        "status": "WAITLIST",
                    }
                )
                continue
            interviewer = min(interviewer_load, key=lambda k: (interviewer_load[k], k))
            slot_time = start_dt + timedelta(minutes=interview_duration_minutes * slot_index)
            schedule.append(
                {
                    "candidate_name": candidate.get("candidate_name", "Unknown"),
                    "email": candidate.get("email"),
                    "date": interview_date,
                    "time": slot_time.strftime("%H:%M"),
                    "interviewer": interviewer,
                    "status": "SCHEDULED",
                }
            )
            interviewer_load[interviewer] += 1
            slot_index += 1

        return {"interviews": schedule, "source": "fallback_calendar"}


# Module-level singleton for reuse.
calendar_provider = CalendarProvider()
