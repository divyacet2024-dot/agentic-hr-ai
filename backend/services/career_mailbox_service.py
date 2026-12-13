"""Poll a careers mailbox and feed supported attachments into unified intake."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from database import get_session_factory
from mcp.providers.email import email_provider
from models.hiring_requirement import HiringRequirement
from services.career_intake_service import CareerIntakeService

JOB_TAG = re.compile(r"^\[job:([0-9a-f-]{36})\]", re.IGNORECASE)


class CareerMailboxService:
    def __init__(self, intake: CareerIntakeService | None = None, provider=email_provider) -> None:
        self.intake = intake or CareerIntakeService()
        self.provider = provider

    def poll(self) -> dict[str, int]:
        return self.provider.poll_careers_mailbox(self._handle_message)

    def _handle_message(self, message: dict[str, Any]) -> bool:
        attachments = message.get("attachments") or []
        if not attachments:
            return True
        job_id = self._job_from_subject(str(message.get("subject", "")))
        sender_email = message.get("sender_email")
        try:
            application_email = self.intake._normalize_email(sender_email)
        except ValueError:
            application_email = None
        sender_name = str(message.get("sender_name") or "").strip() or None

        for attachment in attachments:
            result = self.intake.enqueue(
                filename=attachment["filename"],
                content_type=attachment["content_type"],
                content=attachment["content"],
                source="email",
                requirement_id=job_id,
                applicant_name=sender_name,
                applicant_email=application_email,
            )
            if not result["duplicate"]:
                self.intake.process_application(result["application_id"])
        return True

    def _job_from_subject(self, subject: str) -> str | None:
        match = JOB_TAG.match(subject.strip())
        factory = get_session_factory()
        with factory() as session:
            if match:
                requirement = session.get(HiringRequirement, match.group(1))
                if requirement and requirement.is_public and requirement.status == "active":
                    return requirement.requirement_id
            normalized_subject = subject.strip().casefold()
            if normalized_subject.startswith("application:"):
                normalized_subject = normalized_subject[len("application:"):].strip()
            if not normalized_subject:
                return None
            requirement = session.scalar(select(HiringRequirement).where(
                HiringRequirement.is_public.is_(True),
                HiringRequirement.status == "active",
                HiringRequirement.job_role.ilike(normalized_subject),
            ))
            return requirement.requirement_id if requirement else None
