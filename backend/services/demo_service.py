"""Explicitly approved, auditable demo-only messaging."""
from __future__ import annotations

import logging
import os
from typing import Any

from mcp.providers.email import email_provider
from services.workflow_service import WorkflowService

logger = logging.getLogger(__name__)


class DemoService:
    def __init__(self, mailer=None, workflow_service: WorkflowService | None = None,
                 recipient: str | None = None) -> None:
        self.mailer = mailer or email_provider
        self.workflow = workflow_service or WorkflowService()
        self.recipient = (recipient or os.getenv(
            "DEMO_TEST_EMAIL_RECIPIENT", "divyacet2024@gmail.com"
        )).strip()

    def send_test_email(self, *, actor_id: str, approved: bool) -> dict[str, Any]:
        if not approved:
            raise ValueError("hr_approval_required")
        if not self.recipient:
            raise RuntimeError("demo_test_recipient_not_configured")

        subject = "[DEMO] RecruitAI workflow test"
        body = (
            "This is an HR-approved RecruitAI demonstration message. "
            "It uses synthetic demo data and does not contact any candidate."
        )
        masked_recipient = self._mask_email(self.recipient)
        self.workflow.record_activity(
            "demo.test_email_approved",
            actor_id=actor_id,
            details={"recipient": masked_recipient, "subject": subject},
        )
        try:
            delivery = self.mailer.send_email(
                to=[self.recipient],
                subject=subject,
                body=body,
            )
        except Exception:
            logger.exception("Approved demo test email delivery failed.")
            self.workflow.record_activity(
                "demo.test_email_delivery",
                actor_id=actor_id,
                details={"recipient": masked_recipient, "status": "failed"},
            )
            raise

        status = delivery.get("status", "failed") if isinstance(delivery, dict) else "failed"
        if status not in {"sent", "logged"}:
            status = "failed"
        self.workflow.record_activity(
            "demo.test_email_delivery",
            actor_id=actor_id,
            details={"recipient": masked_recipient, "status": status},
        )
        return {"status": status, "recipient": masked_recipient, "subject": subject}

    @staticmethod
    def _mask_email(value: str) -> str:
        local, separator, domain = value.partition("@")
        if not separator:
            return "[REDACTED]"
        return f"{local[:1]}***@{domain}"
