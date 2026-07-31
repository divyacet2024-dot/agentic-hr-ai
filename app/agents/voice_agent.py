from __future__ import annotations

import logging
import os
from typing import Any, Dict

logger = logging.getLogger(__name__)

try:
    from twilio.rest import Client
except ImportError:  # pragma: no cover - optional dependency
    Client = None


class VoiceNotificationAgent:
    """Trigger outbound phone calls for shortlisted candidates using Twilio Voice API."""

    def __init__(self) -> None:
        self.account_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        self.auth_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        self.from_number = os.getenv("TWILIO_PHONE_NUMBER", "")
        self.client = None

        if Client and self.account_sid and self.auth_token:
            self.client = Client(self.account_sid, self.auth_token)

    def make_candidate_call(
        self,
        phone_number: str,
        candidate_name: str,
        job_title: str,
        interview_date: str,
    ) -> Dict[str, Any]:
        """Create a Twilio voice call and speak a shortlist notification to the candidate."""
        if not phone_number:
            raise ValueError("Phone number is required.")

        message = (
            f"Hello {candidate_name}, congratulations! You have been shortlisted for the {job_title} role. "
            f"Your interview is scheduled for {interview_date}. Please check your email for the meeting link. Thank you."
        )
        twiml = f"<Response><Say>{message}</Say></Response>"

        if not self.client or not self.from_number:
            logger.warning(
                "Twilio credentials are not configured. Voice call for %s was logged only.",
                phone_number,
            )
            return {
                "status": "logged",
                "message": message,
                "twiml": twiml,
                "details": "Twilio credentials are not configured; the call request was logged only.",
            }

        try:
            call = self.client.calls.create(to=phone_number, from_=self.from_number, twiml=twiml)
            return {
                "status": "queued",
                "sid": getattr(call, "sid", None),
                "message": message,
                "twiml": twiml,
            }
        except Exception as exc:  # pragma: no cover - network/credential edge case
            logger.exception("Twilio voice call failed for %s: %s", phone_number, exc)
            return {
                "status": "error",
                "message": message,
                "twiml": twiml,
                "details": str(exc),
            }
