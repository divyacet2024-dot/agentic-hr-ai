from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from mcp.tools import send_email_tool


class EmailSchedulerAgent:
    """Send HTML interview scheduling emails.

    Phase 6: Email delivery is routed through the Email MCP server via
    `send_email_tool`. SMTP credentials are now handled by the MCP email
    provider (single source of truth); this agent no longer talks to SMTP
    directly. The public interface is unchanged.
    """

    def __init__(self) -> None:
        self.smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_username = os.getenv("SMTP_USERNAME", "")
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.from_address = os.getenv("FROM_EMAIL", self.smtp_username)

    def send_interview_emails(
        self,
        candidate_emails: List[str],
        interview_date: str,
        interview_time: str,
        meeting_link: str,
        job_title: str,
    ) -> None:
        if not candidate_emails:
            return

        subject = f"Interview Invitation for {job_title}"
        body = self._build_message_body(interview_date, interview_time, meeting_link, job_title)
        recipients = [email for email in candidate_emails if email]

        if not recipients:
            return

        # Route through the Email MCP server (with fallback to local provider).
        result = send_email_tool(to=recipients, subject=subject, body=body)
        if not result.get("success"):
            raise RuntimeError(result.get("response", {}).get("error", "Email send failed."))

    def _build_message_body(
        self,
        interview_date: str,
        interview_time: str,
        meeting_link: str,
        job_title: str,
    ) -> str:
        """Build the HTML email body for the interview invitation."""
        return f"""
        <html>
          <body style="font-family: Arial, sans-serif; background-color:#f8fafc; padding:24px;">
            <div style="max-width:640px; margin:auto; background:#ffffff; border-radius:12px; overflow:hidden; box-shadow:0 4px 12px rgba(0,0,0,0.08);">
              <div style="background:#1F4E78; color:#ffffff; padding:24px; text-align:center;">
                <h2 style="margin:0;">Congratulations! You've been shortlisted</h2>
              </div>
              <div style="padding:24px; color:#334155;">
                <p>We're pleased to invite you to the next stage of the recruitment process for <strong>{job_title}</strong>.</p>
                <div style="background:#f1f5f9; border-left:4px solid #1F4E78; padding:16px; border-radius:8px; margin:20px 0;">
                  <p style="margin:0 0 8px;"><strong>Date:</strong> {interview_date}</p>
                  <p style="margin:0 0 8px;"><strong>Time:</strong> {interview_time}</p>
                  <p style="margin:0;"><strong>Location/Link:</strong> <a href="{meeting_link}" style="color:#1F4E78;">{meeting_link}</a></p>
                </div>
                <p>Please confirm your availability by joining the interview link below.</p>
                <p style="margin:24px 0;">
                  <a href="{meeting_link}" style="background:#1F4E78; color:#ffffff; text-decoration:none; padding:12px 20px; border-radius:8px; display:inline-block;">Join Interview / Confirm Attendance</a>
                </p>
                <p style="margin-top:24px;">Best regards,<br/>Recruitment Team</p>
              </div>
            </div>
          </body>
        </html>
        """
