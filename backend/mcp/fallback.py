"""Graceful fallback orchestration for the MCP layer (Phase 6).

`FallbackManager` delegates MCP tool calls to the local provider modules
(`mcp.providers.*`) when an MCP server is unavailable or unconfigured. The
business logic lives ONLY in the providers — this manager only routes tool
names to the correct provider method and records the fallback reason.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from mcp.providers import (
    CalendarProvider,
    EmailProvider,
    FileStorageProvider,
    HRDatabaseProvider,
    VoiceProvider,
)


class FallbackManager:
    """Delegates MCP tool calls to local providers when a server is unavailable.

    Single responsibility: fallback orchestration (routing) only. Business logic
    is owned by the provider modules.
    """

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.calendar = CalendarProvider()
        self.email = EmailProvider(logger=self.logger)
        self.file_storage = FileStorageProvider()
        self.hr_database = HRDatabaseProvider()
        self.voice = VoiceProvider(logger=self.logger)

    def call(self, server: str, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Invoke a local fallback provider for the given tool."""
        try:
            if server == "calendar":
                return self._calendar(tool_name, arguments)
            if server == "email":
                return self._email(tool_name, arguments)
            if server == "file_storage":
                return self._file_storage(tool_name, arguments)
            if server == "hr_database":
                return self._hr_database(tool_name, arguments)
            if server == "voice":
                return self._voice(tool_name, arguments)
        except Exception as exc:
            self.logger.exception("Fallback provider %s failed for tool %s: %s", server, tool_name, exc)
            return {"error": str(exc), "source": f"fallback_{server}", "tool": tool_name}

        return {"error": f"No fallback provider for server {server} tool {tool_name}", "source": "fallback"}

    def _calendar(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "calendar.schedule_interviews":
            return self.calendar.schedule_interviews(
                candidates=arguments.get("candidates", []),
                interview_date=arguments.get("interview_date", ""),
                interview_start_time=arguments.get("interview_start_time", "09:00"),
                interview_duration_minutes=arguments.get("interview_duration_minutes", 60),
                interviewers=arguments.get("interviewers"),
                max_per_interviewer=arguments.get("max_interviews_per_interviewer", 5),
            )
        return {"error": f"Unknown calendar tool {tool_name}", "source": "fallback_calendar"}

    def _email(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name in ("email.send", "email.send_bulk"):
            to = arguments.get("to", [])
            if tool_name == "email.send_bulk" and not to:
                to = [
                    c.get("email")
                    for c in arguments.get("candidates", [])
                    if c.get("email")
                ]
            return self.email.send_email(
                to=to,
                subject=arguments.get("subject", ""),
                body=arguments.get("body", ""),
                cc=arguments.get("cc"),
            )
        return {"error": f"Unknown email tool {tool_name}", "source": "fallback_email"}

    def _file_storage(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "file_storage.list_resumes":
            return self.file_storage.list_resumes()
        if tool_name == "file_storage.read_resume":
            return self.file_storage.read_resume(arguments.get("path", ""))
        if tool_name == "file_storage.read_resume_text":
            return self.file_storage.read_resume_text(arguments.get("path", ""))
        return {"error": f"Unknown file_storage tool {tool_name}", "source": "fallback_file_storage"}

    def _hr_database(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "hr_database.upsert_candidate":
            return self.hr_database.upsert_candidate(arguments.get("candidate", {}))
        if tool_name == "hr_database.query_candidates":
            return self.hr_database.query_candidates(arguments.get("filters"))
        return {"error": f"Unknown hr_database tool {tool_name}", "source": "fallback_hr_database"}

    def _voice(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "voice.make_candidate_call":
            return self.voice.make_candidate_call(
                phone_number=arguments.get("phone_number", ""),
                candidate_name=arguments.get("candidate_name", "Candidate"),
                job_title=arguments.get("job_title", ""),
                interview_date=arguments.get("interview_date", ""),
            )
        return {"error": f"Unknown voice tool {tool_name}", "source": "fallback_voice"}


# Module-level singleton for reuse.
fallback_manager = FallbackManager()
