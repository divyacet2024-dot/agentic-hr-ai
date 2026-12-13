"""Voice provider (fallback for the Voice MCP server).

Implements the Voice MCP tool contract for outbound candidate calls. When
Twilio credentials are configured, triggers a call via Twilio; otherwise logs
the call. This is the single source of truth for the local voice-call path.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional

try:
    from twilio.rest import Client as _TwilioClient
except ImportError:  # pragma: no cover - optional dependency
    _TwilioClient = None


class VoiceProvider:
    """Local fallback for the Voice MCP server (Twilio outbound calls)."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.account_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        self.auth_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        self.from_number = os.getenv("TWILIO_PHONE_NUMBER", "")
        self.client = None
        if _TwilioClient and self.account_sid and self.auth_token:
            try:
                self.client = _TwilioClient(self.account_sid, self.auth_token)
            except Exception as exc:  # pragma: no cover
                self.logger.warning("Failed to init Twilio client: %s", exc)

    def make_candidate_call(
        self,
        phone_number: str,
        candidate_name: str,
        job_title: str,
        interview_date: str,
    ) -> Dict[str, Any]:
        """Trigger a shortlist-notification voice call to a candidate."""
        if not phone_number:
            return {
                "status": "error",
                "message": "Phone number is required.",
                "source": "fallback_voice",
            }

        message = (
            f"Hello {candidate_name}, congratulations! You have been shortlisted for the "
            f"{job_title} role. Your interview is scheduled for {interview_date}. "
            f"Please check your email for the meeting link. Thank you."
        )
        twiml = f"<Response><Say>{message}</Say></Response>"

        if not self.client or not self.from_number:
            self.logger.warning(
                "Twilio credentials are not configured. Voice call for %s was logged only.",
                phone_number,
            )
            return {
                "status": "logged",
                "message": message,
                "twiml": twiml,
                "details": "Twilio credentials are not configured; the call request was logged only.",
                "source": "fallback_voice",
            }

        try:
            call = self.client.calls.create(
                to=phone_number, from_=self.from_number, twiml=twiml
            )
            return {
                "status": "queued",
                "sid": getattr(call, "sid", None),
                "message": message,
                "twiml": twiml,
                "source": "fallback_voice",
            }
        except Exception as exc:  # pragma: no cover - network/credential edge case
            self.logger.exception("Twilio voice call failed for %s: %s", phone_number, exc)
            return {
                "status": "error",
                "message": message,
                "twiml": twiml,
                "details": str(exc),
                "source": "fallback_voice",
            }


# Module-level singleton for reuse.
voice_provider = VoiceProvider()
