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


class NotificationAgent:
    """Generate notification payloads for scheduled interviews."""

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        memory: Optional[Any] = None,
        workflow_id: str = "unknown",
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.memory = memory
        self.workflow_id = workflow_id

    def generate_notifications(self, interview_schedule: List[Dict[str, Any]]) -> Dict[str, Any]:
        notifications: List[Dict[str, Any]] = []
        channel_summaries: Dict[str, int] = {"email": 0, "sms": 0, "teams": 0}

        for entry in interview_schedule:
            if not isinstance(entry, dict):
                continue

            payload = {
                "candidate_name": entry.get("candidate_name"),
                "email": entry.get("email"),
                "interview_date": entry.get("date"),
                "interview_time": entry.get("time"),
                "interviewer": entry.get("interviewer"),
                "meeting_mode": entry.get("meeting_mode"),
                "meeting_link": entry.get("meeting_link"),
                "status": entry.get("status"),
            }
            notifications.append(payload)
            self._record_memory(payload)
            channel_summaries["email"] += 1
            channel_summaries["sms"] += 1
            channel_summaries["teams"] += 1

        hr_summary = {
            "total_notifications": len(notifications),
            "scheduled": sum(1 for n in notifications if n.get("status") == "SCHEDULED"),
            "waitlisted": sum(1 for n in notifications if n.get("status") == "WAITLIST"),
            "channels": channel_summaries,
        }

        self.logger.info("Generated %s notification payloads for interview schedule.", len(notifications))
        return {"notifications": notifications, "hr_summary": hr_summary}

    def _record_memory(self, notification_payload: Dict[str, Any]) -> None:
        if self.memory is None:
            return

        try:
            self.memory.record_step(
                workflow_id=self.workflow_id,
                agent_name="notification_agent",
                status=AgentStatus.SUCCESS,
                start_time=datetime.utcnow(),
                end_time=datetime.utcnow(),
                details={"notification": notification_payload},
            )
        except Exception:
            self.logger.warning("Unable to record NotificationAgent event in memory for %s.", notification_payload.get("candidate_name"))
