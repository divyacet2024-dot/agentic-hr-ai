"""Auth domain models for the Enterprise Authentication & Authorization layer.

Plain dataclasses (no ORM coupling) so the auth layer stays framework-agnostic
and works with any persistence backend (in-memory now, DB later).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass
class User:
    """A platform user with an assigned RBAC role."""

    user_id: str
    email: str
    password_hash: str
    name: str
    role: str = "recruiter"
    #: The company this user belongs to. Every row they create inherits it.
    tenant_id: str = "default"
    is_active: bool = True
    created_at: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, include_secret: bool = False) -> dict:
        """Return a serializable dict (never includes hash unless requested)."""
        data = {
            "user_id": self.user_id,
            "email": self.email,
            "name": self.name,
            "role": self.role,
            "tenant_id": self.tenant_id,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
        }
        if include_secret:
            data["password_hash"] = self.password_hash
        if self.metadata:
            data["metadata"] = self.metadata
        return data


@dataclass
class Session:
    """A server-side session bound to an opaque refresh token."""

    session_id: str
    user_id: str
    refresh_token: str
    expires_at: datetime
    created_at: datetime = field(default_factory=datetime.utcnow)
    revoked: bool = False
    rotated_from: Optional[str] = None

    def to_dict(self) -> dict:
        """Return a serializable dict (never includes the raw token)."""
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "expires_at": self.expires_at.isoformat(),
            "created_at": self.created_at.isoformat(),
            "revoked": self.revoked,
            "rotated_from": self.rotated_from,
        }


@dataclass
class TokenPair:
    """A pair of JWT access token + opaque refresh token."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900  # seconds (matches access token TTL)
