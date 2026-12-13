from __future__ import annotations

import os
import sys
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from mcp.providers.email import EmailProvider


class FakeImap:
    def __init__(self, raw_message):
        self.raw_message = raw_message
        self.marked_read = False

    def login(self, username, password):
        return "OK", []

    def select(self, mailbox):
        return "OK", []

    def uid(self, command, *args):
        if command == "search":
            return "OK", [b"123"]
        if command == "fetch":
            return "OK", [(b"123 (RFC822)", self.raw_message), b")"]
        if command == "store":
            self.marked_read = True
            return "OK", []
        raise AssertionError(f"Unexpected IMAP command: {command}")

    def logout(self):
        return "BYE", []


class TestCareersMailboxProvider(unittest.TestCase):
    def test_unread_resume_attachment_is_extracted_and_marked_read_after_handling(self):
        message = EmailMessage()
        message["From"] = "Applicant Name <applicant@example.test>"
        message["Subject"] = "Application: Python Developer"
        message.set_content("Please find my resume attached.")
        message.add_attachment(
            b"%PDF-1.7\nresume contents",
            maintype="application",
            subtype="pdf",
            filename="candidate.pdf",
        )
        fake_imap = FakeImap(message.as_bytes())
        received = []

        with patch.dict(os.environ, {
            "CAREERS_IMAP_HOST": "imap.example.test",
            "CAREERS_IMAP_USERNAME": "careers@example.test",
            "CAREERS_IMAP_PASSWORD": "test-password",
            "CAREERS_IMAP_PORT": "993",
            "CAREERS_IMAP_FOLDER": "INBOX",
        }):
            with patch("imaplib.IMAP4_SSL", return_value=fake_imap):
                result = EmailProvider().poll_careers_mailbox(
                    lambda item: received.append(item) or True
                )

        self.assertEqual(result, {"inspected": 1, "handled": 1, "failed": 0})
        self.assertTrue(fake_imap.marked_read)
        self.assertEqual(received[0]["sender_name"], "Applicant Name")
        self.assertEqual(received[0]["sender_email"], "applicant@example.test")
        self.assertEqual(received[0]["attachments"][0]["filename"], "candidate.pdf")
        self.assertEqual(received[0]["attachments"][0]["content"], b"%PDF-1.7\nresume contents")


if __name__ == "__main__":
    unittest.main()
