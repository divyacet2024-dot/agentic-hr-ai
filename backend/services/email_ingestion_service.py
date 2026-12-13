"""Email ingestion service for careers mailbox."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from services.intake_service import IntakeService


class EmailIngestionService:
    """Polls a careers mailbox and creates candidate + application records."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.intake = IntakeService(logger=logger)

    def poll_mailbox(self, mailbox: str = "careers@recruitai.com") -> List[Dict[str, Any]]:
        """Poll the careers mailbox for new applications with resume attachments.

        In production, this would connect via IMAP/SMTP and extract attachments.
        For now, returns an empty list (no live mailbox configured).
        """
        self.logger.info("Polling mailbox %s for new applications", mailbox)
        # TODO: Implement IMAP polling using the email connector
        # Extract resume attachments, create Candidate + Application records
        return []

    def process_email_attachment(self, attachment_path: str, sender_email: str,
                                  sender_name: str, job_slug: Optional[str] = None) -> Dict[str, Any]:
        """Process a single email attachment as a job application."""
        from services.intake_service import IntakeService
        intake = IntakeService(logger=self.logger)
        return intake.process_resume(attachment_path, source="email", job_id=job_slug)
