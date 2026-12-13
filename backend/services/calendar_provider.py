"""Calendar provider boundary with a persistent demo provider and Google API."""
from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select

from auth.models import User
from database import Base
from models.interview import CalendarOAuthCredential, CalendarOAuthState, Interview
from services.token_encryption import TokenCipher


class CalendarProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class CalendarEventResult:
    provider: str
    external_event_id: str | None
    meeting_link: str


class CalendarProvider(Protocol):
    name: str

    def schedule(
        self,
        *,
        interview: Interview,
        job_title: str,
        candidate_name: str,
        manager: User | None,
        session_factory: Any,
    ) -> CalendarEventResult: ...


class MockCalendarProvider:
    name = "mock"

    def schedule(self, *, interview: Interview, job_title: str, candidate_name: str,
                 manager: User | None, session_factory: Any) -> CalendarEventResult:
        return CalendarEventResult(
            provider=self.name,
            external_event_id=f"mock-{uuid4()}",
            meeting_link=f"https://mock-meet.invalid/{interview.interview_id}",
        )


class GoogleCalendarProvider:
    name = "google"

    def __init__(self) -> None:
        self.client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
        self.client_secret = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
        self.redirect_uri = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
        if not self.client_id or not self.client_secret or not self.redirect_uri:
            raise CalendarProviderError("Google Calendar OAuth is not configured.")

    @staticmethod
    def authorization_url(user_id: str, session_factory: Any) -> str:
        client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
        redirect_uri = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
        if not client_id or not redirect_uri:
            raise CalendarProviderError("Google Calendar OAuth is not configured.")
        state = secrets.token_urlsafe(32)
        with session_factory() as session:
            session.add(CalendarOAuthState(
                state_hash=__import__("hashlib").sha256(state.encode("utf-8")).hexdigest(),
                user_id=user_id,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            ))
            session.commit()
        query = urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/calendar.events",
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        })
        return f"https://accounts.google.com/o/oauth2/v2/auth?{query}"

    @staticmethod
    def complete_authorization(code: str, state: str, session_factory: Any) -> str:
        import hashlib

        state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
        with session_factory() as session:
            oauth_state = session.get(CalendarOAuthState, state_hash)
            if oauth_state is None or oauth_state.expires_at <= datetime.now(timezone.utc):
                raise CalendarProviderError("Google Calendar authorization state is invalid or expired.")
            user_id = oauth_state.user_id
            session.delete(oauth_state)
            session.commit()

        client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
        client_secret = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
        redirect_uri = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
        if not client_id or not client_secret or not redirect_uri:
            raise CalendarProviderError("Google Calendar OAuth is not configured.")
        token_data = GoogleCalendarProvider._post_form(
            "https://oauth2.googleapis.com/token",
            {
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")
        if not access_token or not refresh_token:
            raise CalendarProviderError("Google did not return the tokens required for offline calendar access.")
        cipher = TokenCipher("CALENDAR_TOKEN_ENCRYPTION_KEY")
        with session_factory() as session:
            session.merge(CalendarOAuthCredential(
                user_id=user_id,
                access_token_encrypted=cipher.encrypt(access_token),
                refresh_token_encrypted=cipher.encrypt(refresh_token),
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=int(token_data.get("expires_in", 3600))),
                scopes=["https://www.googleapis.com/auth/calendar.events"],
            ))
            session.commit()
        return user_id

    def schedule(self, *, interview: Interview, job_title: str, candidate_name: str,
                 manager: User | None, session_factory: Any) -> CalendarEventResult:
        if manager is None:
            raise CalendarProviderError("A hiring manager must be assigned before using Google Calendar.")
        token = self._access_token(manager.user_id, session_factory)
        start = interview.scheduled_at.astimezone(timezone.utc)
        end = start + timedelta(minutes=30)
        body = {
            "summary": f"First-round interview: {job_title}",
            "description": "AI-assisted first-round interview. Candidate outreach is sent separately after consent.",
            "start": {"dateTime": start.isoformat(), "timeZone": "UTC"},
            "end": {"dateTime": end.isoformat(), "timeZone": "UTC"},
            "attendees": [{"email": manager.email}],
            "conferenceData": {
                "createRequest": {
                    "requestId": interview.interview_id,
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                }
            },
        }
        response = self._request_json(
            "POST",
            "https://www.googleapis.com/calendar/v3/calendars/primary/events?conferenceDataVersion=1&sendUpdates=none",
            token,
            body,
        )
        conference = response.get("conferenceData", {}).get("entryPoints", [])
        meet = next((entry.get("uri") for entry in conference if entry.get("entryPointType") == "video"), None)
        event_link = meet or response.get("htmlLink")
        if not response.get("id") or not event_link:
            raise CalendarProviderError("Google Calendar did not return an event ID and meeting link.")
        return CalendarEventResult("google", response["id"], event_link)

    def _access_token(self, user_id: str, session_factory: Any) -> str:
        cipher = TokenCipher("CALENDAR_TOKEN_ENCRYPTION_KEY")
        with session_factory() as session:
            record = session.get(CalendarOAuthCredential, user_id)
            if record is None:
                raise CalendarProviderError("The hiring manager has not connected Google Calendar.")
            if record.expires_at > datetime.now(timezone.utc) + timedelta(seconds=60):
                return cipher.decrypt(record.access_token_encrypted)
            refresh = cipher.decrypt(record.refresh_token_encrypted)
            token_data = self._post_form(
                "https://oauth2.googleapis.com/token",
                {
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "refresh_token": refresh,
                    "grant_type": "refresh_token",
                },
            )
            access_token = token_data.get("access_token")
            if not access_token:
                raise CalendarProviderError("Google Calendar token refresh failed.")
            record.access_token_encrypted = cipher.encrypt(access_token)
            record.expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(token_data.get("expires_in", 3600)))
            session.commit()
            return access_token

    @staticmethod
    def _post_form(url: str, values: dict[str, str]) -> dict[str, Any]:
        data = urlencode(values).encode("utf-8")
        request = Request(url, data=data, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"})
        return GoogleCalendarProvider._open_json(request)

    @staticmethod
    def _request_json(method: str, url: str, token: str, body: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            method=method,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        return GoogleCalendarProvider._open_json(request)

    @staticmethod
    def _open_json(request: Request) -> dict[str, Any]:
        try:
            with urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, OSError, json.JSONDecodeError) as exc:
            raise CalendarProviderError("Google Calendar request failed.") from exc


def get_calendar_provider() -> CalendarProvider:
    provider = os.getenv("CALENDAR_PROVIDER", "mock").strip().casefold()
    if provider == "mock":
        return MockCalendarProvider()
    if provider == "google":
        return GoogleCalendarProvider()
    raise CalendarProviderError("CALENDAR_PROVIDER must be 'mock' or 'google'.")
