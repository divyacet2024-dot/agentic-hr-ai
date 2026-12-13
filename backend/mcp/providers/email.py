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
        attachments: Optional[List[tuple[str, bytes, str]]] = None,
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
            self._send_via_smtp(to, subject, body, cc or [], attachments or [])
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

    def _send_via_smtp(
        self,
        to: List[str],
        subject: str,
        body: str,
        cc: List[str],
        attachments: List[tuple[str, bytes, str]],
    ) -> None:
        import smtplib
        from email.message import EmailMessage

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.from_address
        message["To"] = ", ".join(to)
        if cc:
            message["Cc"] = ", ".join(cc)
        message.set_content(body)
        for filename, content, content_type in attachments:
            maintype, _, subtype = content_type.partition("/")
            message.add_attachment(
                content,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=filename,
            )

        with smtplib.SMTP(self.smtp_host, self.smtp_port) as smtp:
            smtp.starttls()
            smtp.login(self.smtp_username, self.smtp_password)
            smtp.send_message(message)

    def poll_careers_mailbox(self, handler) -> Dict[str, int]:
        """Pass unread PDF/DOCX attachments to a callback and mark handled mail read."""
        import imaplib
        from email import policy
        from email.parser import BytesParser
        from email.utils import parseaddr
        from pathlib import PurePosixPath

        host = os.getenv("CAREERS_IMAP_HOST", "").strip()
        username = os.getenv("CAREERS_IMAP_USERNAME", "").strip()
        password = os.getenv("CAREERS_IMAP_PASSWORD", "")
        if not host or not username or not password:
            raise RuntimeError("Careers mailbox IMAP credentials are not configured.")
        port = int(os.getenv("CAREERS_IMAP_PORT", "993"))
        mailbox = os.getenv("CAREERS_IMAP_FOLDER", "INBOX").strip() or "INBOX"
        server = imaplib.IMAP4_SSL(host, port)
        handled = 0
        failed = 0
        inspected = 0
        try:
            server.login(username, password)
            status, _ = server.select(mailbox)
            if status != "OK":
                raise RuntimeError("Could not select the careers mailbox folder.")
            status, data = server.uid("search", None, "UNSEEN")
            if status != "OK":
                raise RuntimeError("Could not search unread careers messages.")
            message_ids = (data[0] or b"").split()[-25:]
            for message_id in message_ids:
                inspected += 1
                status, parts = server.uid("fetch", message_id, "(RFC822)")
                if status != "OK":
                    failed += 1
                    continue
                raw_message = next(
                    (part[1] for part in parts if isinstance(part, tuple) and isinstance(part[1], bytes)),
                    None,
                )
                if raw_message is None:
                    failed += 1
                    continue
                message = BytesParser(policy=policy.default).parsebytes(raw_message)
                sender_name, sender_email = parseaddr(message.get("From", ""))
                attachments = []
                for part in message.iter_attachments():
                    filename = part.get_filename() or ""
                    suffix = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
                    if suffix not in {".pdf", ".docx"}:
                        continue
                    content = part.get_payload(decode=True) or b""
                    if not content or len(content) > 15 * 1024 * 1024:
                        continue
                    attachments.append({
                        "filename": filename,
                        "content_type": part.get_content_type(),
                        "content": content,
                    })
                try:
                    was_handled = handler({
                        "sender_name": sender_name,
                        "sender_email": sender_email,
                        "subject": str(message.get("Subject", "")),
                        "attachments": attachments,
                    })
                except Exception:
                    self.logger.error("Careers mailbox message processing failed.")
                    was_handled = False
                if was_handled:
                    server.uid("store", message_id, "+FLAGS", r"(\Seen)")
                    handled += 1
                else:
                    failed += 1
            return {"inspected": inspected, "handled": handled, "failed": failed}
        finally:
            try:
                server.logout()
            except Exception:
                self.logger.warning("Careers mailbox connection closed before logout.")


# Module-level singleton for reuse.
email_provider = EmailProvider()
