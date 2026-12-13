"""Pydantic schemas for the Enterprise Authentication layer (Phase 9)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """Credentials for /api/auth/login."""

    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class RefreshRequest(BaseModel):
    """Body for /api/auth/refresh (refresh token)."""

    refresh_token: str = Field(..., min_length=1)


class TokenResponse(BaseModel):
    """Response returned on login/refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: Dict[str, Any]


class UserCreateRequest(BaseModel):
    """Body for creating a user (admin only)."""

    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=8)
    name: str = Field(..., min_length=1)
    role: str = Field(default="recruiter")


class UserUpdateRoleRequest(BaseModel):
    """Body for changing a user's role (admin only)."""

    role: str = Field(..., min_length=1)


class UserResponse(BaseModel):
    """Safe user representation (no password/hash)."""

    user_id: str
    email: str
    name: str
    role: str
    is_active: bool
    created_at: str


class MeResponse(BaseModel):
    """Response for /api/auth/me."""

    user: Dict[str, Any]
    permissions: List[str]
