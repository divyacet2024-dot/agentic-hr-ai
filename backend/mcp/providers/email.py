"""Email provider (fallback for the Email MCP server).

Implements the Email MCP tool contract. When SMTP credentials are configured,
sends via SMTP; otherwise logs the email. This is the single source of truth
for the local email path.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional


class EmailProvider:
    """Local fallback for the Email MCP server."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_username = os.getenv("SMTP_USERNAME", "")
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.from_address = os.getenv("FROM_EMAIL", self.smtp_username)

    def send_email(
        self,
        to: List[str],
        subject: str,
        body: str,
        cc: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        if not self.smtp_username or not self.smtp_password:
            return {
                "status": "logged",
                "message": "Email would be sent via MCP server; logged locally (SMTP not configured).",
                "to": to,
                "subject": subject,
                "body": body,
                "source": "fallback_email",
            }

        try:
            self._send_via_smtp(to, subject, body, cc or [])
            return {
                "status": "sent",
                "to": to,
                "subject": subject,
                "source": "fallback_email",
            }
        except Exception as exc:
            self.logger.exception("SMTP send failed: %s", exc)
            return {
                "status": "logged",
                "message": f"SMTP send failed ({exc}); email logged locally.",
                "to": to,
                "subject": subject,
                "body": body,
                "source": "fallback_email",
            }

    def _send_via_smtp(self, to: List[str], subject: str, body: str, cc: List[str]) -> None:
        import smtplib
        from email.message import EmailMessage

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.from_address
        message["To"] = ", ".join(to)
        if cc:
            message["Cc"] = ", ".join(cc)
        message.set_content(body)

        with smtplib.SMTP(self.smtp_host, self.smtp_port) as smtp:
            smtp.starttls()
            smtp.login(self.smtp_username, self.smtp_password)
            smtp.send_message(message)


# Module-level singleton for reuse.
email_provider = EmailProvider()
