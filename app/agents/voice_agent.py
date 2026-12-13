from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from mcp.tools.voice_tools import make_candidate_call_tool


class VoiceNotificationAgent:
    """Trigger outbound phone calls for shortlisted candidates.

    Phase 6: Voice delivery is routed through the Voice MCP server via
    `make_candidate_call_tool`. Twilio credentials are handled by the MCP voice
    provider (single source of truth); this agent no longer talks to Twilio
    directly. The public interface is unchanged.
    """

    def __init__(self) -> None:
        self.account_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        self.auth_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        self.from_number = os.getenv("TWILIO_PHONE_NUMBER", "")

    def make_candidate_call(
        self,
        phone_number: str,
        candidate_name: str,
        job_title: str,
        interview_date: str,
    ) -> Dict[str, Any]:
        """Create a voice call and speak a shortlist notification to the candidate."""
        if not phone_number:
            raise ValueError("Phone number is required.")

        # Route through the Voice MCP server (with fallback to local provider).
        result = make_candidate_call_tool(
            phone_number=phone_number,
            candidate_name=candidate_name,
            job_title=job_title,
            interview_date=interview_date,
        )

        data = result.get("data", {})
        if isinstance(data, dict) and data.get("status") == "error":
            raise RuntimeError(data.get("details", "Voice call failed."))

        return data if isinstance(data, dict) else {"status": "unknown", "data": data}
