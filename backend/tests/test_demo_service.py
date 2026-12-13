from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.demo_service import DemoService


class Mailer:
    def __init__(self, status: str = "sent") -> None:
        self.status = status
        self.messages: list[dict[str, object]] = []

    def send_email(self, **message):
        self.messages.append(message)
        return {"status": self.status}


class Workflow:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def record_activity(self, event_type: str, **kwargs):
        self.events.append({"event_type": event_type, **kwargs})
        return {}


def test_demo_email_requires_approval() -> None:
    mailer = Mailer()
    workflow = Workflow()
    service = DemoService(mailer, workflow, "divyacet2024@gmail.com")

    with pytest.raises(ValueError, match="hr_approval_required"):
        service.send_test_email(actor_id="hr-1", approved=False)

    assert mailer.messages == []
    assert workflow.events == []


def test_approved_demo_email_is_tagged_and_audited_without_storing_full_recipient() -> None:
    mailer = Mailer()
    workflow = Workflow()
    service = DemoService(mailer, workflow, "divyacet2024@gmail.com")

    result = service.send_test_email(actor_id="hr-1", approved=True)

    assert result["status"] == "sent"
    assert result["recipient"] == "d***@gmail.com"
    assert mailer.messages[0]["to"] == ["divyacet2024@gmail.com"]
    assert str(mailer.messages[0]["subject"]).startswith("[DEMO]")
    assert [event["event_type"] for event in workflow.events] == [
        "demo.test_email_approved",
        "demo.test_email_delivery",
    ]
    assert "divyacet2024@gmail.com" not in repr(workflow.events)


def test_unconfigured_mailer_is_reported_as_logged_not_sent() -> None:
    result = DemoService(
        Mailer("logged"),
        Workflow(),
        "divyacet2024@gmail.com",
    ).send_test_email(actor_id="hr-1", approved=True)

    assert result["status"] == "logged"
