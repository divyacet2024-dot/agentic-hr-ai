from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import List


class EmailSchedulerAgent:
    """Send HTML interview scheduling emails using SMTP."""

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

        if not self.smtp_username or not self.smtp_password:
            raise RuntimeError("SMTP credentials are not configured.")

        message = self._build_message(interview_date, interview_time, meeting_link, job_title)

        with smtplib.SMTP(self.smtp_host, self.smtp_port) as smtp:
            smtp.starttls()
            smtp.login(self.smtp_username, self.smtp_password)
            for email in candidate_emails:
                if not email:
                    continue
                msg = message
                msg["To"] = email
                smtp.send_message(msg)

    def _build_message(self, interview_date: str, interview_time: str, meeting_link: str, job_title: str) -> EmailMessage:
        email = EmailMessage()
        email["Subject"] = f"Interview Invitation for {job_title}"
        email["From"] = self.from_address
        email.set_content("Your interview invitation is ready. Please view the HTML version of this email.", subtype="plain")

        html_body = f"""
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
        email.set_content(html_body, subtype="html")
        return email
