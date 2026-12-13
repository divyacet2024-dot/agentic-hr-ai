"""SessionManager for the Enterprise Authentication layer (Phase 9).

Manages server-side sessions bound to opaque, rotating refresh tokens. Because
refresh tokens are stored server-side, they can be revoked on logout and rotated
on every use (replay detection).

Single responsibility (SOLID): refresh-token/session lifecycle ONLY.
"""
from __future__ import annotations

import logging
import secrets
import threading
from datetime import datetime, timedelta
from typing import Dict, Optional

from auth.config import AuthConfig, auth_config
from auth.models import Session

logger = logging.getLogger(__name__)


class SessionManager:
    """In-memory session store with refresh-token rotation and revocation."""

    def __init__(self, config: Optional[AuthConfig] = None) -> None:
        self.config = config or auth_config
        # token -> Session (indexed by the raw refresh token for O(1) lookup).
        self._sessions: Dict[str, Session] = {}
        # session_id -> Session (for user/session listing).
        self._by_id: Dict[str, Session] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # Creation                                                            #
    # ------------------------------------------------------------------ #

    def create_session(self, user_id: str) -> Session:
        """Create a new session with a fresh opaque refresh token."""
        token = self._generate_token()
        now = datetime.utcnow()
        session = Session(
            session_id=self._generate_token(prefix="sess"),
            user_id=user_id,
            refresh_token=token,
            expires_at=now + timedelta(days=self.config.refresh_token_expiry_days),
            created_at=now,
        )
        with self._lock:
            self._sessions[token] = session
            self._by_id[session.session_id] = session
        return session

    # ------------------------------------------------------------------ #
    # Lookup / validation                                                 #
    # ------------------------------------------------------------------ #

    def get_session(self, refresh_token: str) -> Optional[Session]:
        """Return the session bound to a refresh token, or None."""
        return self._sessions.get(refresh_token)

    def is_valid(self, refresh_token: str) -> bool:
        """Return True if the token maps to a live, non-expired, non-revoked session."""
        session = self.get_session(refresh_token)
        if session is None or session.revoked:
            return False
        if datetime.utcnow() > session.expires_at:
            self.revoke(refresh_token)
            return False
        return True

    def sessions_for_user(self, user_id: str):
        """Yield live sessions belonging to a user."""
        now = datetime.utcnow()
        for session in self._by_id.values():
            if session.user_id == user_id and not session.revoked and now <= session.expires_at:
                yield session

    # ------------------------------------------------------------------ #
    # Rotation & revocation                                               #
    # ------------------------------------------------------------------ #

    def rotate(self, refresh_token: str) -> Optional[Session]:
        """Rotate a refresh token: revoke the old one, issue a new one.

        Returns the NEW session (with the new token) or None if the input token
        was invalid/expired/revoked. This detects replay: a reused rotated token
        will fail validation.
        """
        session = self.get_session(refresh_token)
        if session is None or session.revoked:
            return None
        if datetime.utcnow() > session.expires_at:
            self.revoke(refresh_token)
            return None

        new_token = self._generate_token()
        new_session = Session(
            session_id=session.session_id,  # keep same session id across rotation
            user_id=session.user_id,
            refresh_token=new_token,
            expires_at=session.expires_at,
            created_at=session.created_at,
            rotated_from=refresh_token,
        )
        with self._lock:
            # Revoke old token, replace with new.
            old = self._sessions.pop(refresh_token, None)
            if old is not None:
                old.revoked = True
            self._sessions[new_token] = new_session
            self._by_id[session.session_id] = new_session
        return new_session

    def revoke(self, refresh_token: str) -> bool:
        """Revoke a session by its refresh token (logout)."""
        with self._lock:
            session = self._sessions.pop(refresh_token, None)
            if session is not None:
                session.revoked = True
                self._by_id.pop(session.session_id, None)
                return True
        return False

    def revoke_all_for_user(self, user_id: str) -> int:
        """Revoke all sessions for a user (e.g., password change)."""
        count = 0
        with self._lock:
            for token, session in list(self._sessions.items()):
                if session.user_id == user_id:
                    self._sessions.pop(token, None)
                    self._by_id.pop(session.session_id, None)
                    session.revoked = True
                    count += 1
        return count

    def cleanup_expired(self) -> int:
        """Remove expired sessions (called opportunistically)."""
        now = datetime.utcnow()
        count = 0
        with self._lock:
            for token, session in list(self._sessions.items()):
                if now > session.expires_at:
                    self._sessions.pop(token, None)
                    self._by_id.pop(session.session_id, None)
                    count += 1
        return count

    def summary(self) -> dict:
        """Return a serializable summary (no raw tokens)."""
        return {
            "active_sessions": len(
                [s for s in self._by_id.values() if not s.revoked]
            ),
            "total_sessions": len(self._by_id),
        }

    # ------------------------------------------------------------------ #
    # Helpers                                                             #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _generate_token(prefix: str = "rt") -> str:
        return f"{prefix}_{secrets.token_urlsafe(48)}"


# Module-level singleton.
session_manager = SessionManager()
