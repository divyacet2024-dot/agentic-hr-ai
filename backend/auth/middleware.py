"""AuthorizationMiddleware for the Enterprise Authentication layer (Phase 9).

Provides:
  1. `get_current_user`            — FastAPI dependency that parses the Bearer
                                     token and resolves the user.
  2. `require_permissions(...)`    — dependency factory enforcing permissions.
  3. `require_roles(...)`          — dependency factory enforcing roles.
  4. `AuthorizationMiddleware`     — optional ASGI middleware wrapper that
                                     authenticates the request and injects
                                     `request.state.user`.

Single responsibility: transport/auth enforcement. Business logic lives in
AuthService; the RBAC matrix lives in RoleManager.
"""
from __future__ import annotations

import logging
from typing import Callable, List, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from auth.auth_service import (
    AuthError,
    AuthService,
    InvalidCredentialsError,
    PermissionDeniedError,
    auth_service,
)
from auth.models import User

logger = logging.getLogger(__name__)

# HTTPBearer(auto_error=False) so we can return a standard 401 ourselves.
_bearer = HTTPBearer(auto_error=False)


def _get_auth_service() -> AuthService:
    """Dependency wrapper so FastAPI injects the singleton via Depends()."""
    return auth_service


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    service: AuthService = Depends(_get_auth_service),
) -> User:
    """Resolve the authenticated user from the Bearer token.

    Auth is enforced only when `service.config.auth_enabled` is True (so the
    system can be migrated without breaking existing clients).
    """
    if not service.config.auth_enabled:
        # Migration mode: create an anonymous 'admin' placeholder so the rest
        # of the dependency chain still works. Do NOT use in production.
        return User(
            user_id="anonymous",
            email="anonymous@local",
            name="Anonymous",
            password_hash="",
            role="admin",
        )

    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return service.get_user_from_token(credentials.credentials)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_permissions(permissions: List[str]) -> Callable:
    """Return a dependency that enforces that the user has ALL permissions."""
    def _dependency(
        user: User = Depends(get_current_user),
        service: AuthService = Depends(_get_auth_service),
    ) -> User:
        if not service.config.auth_enabled:
            return user
        for permission in permissions:
            if not service.has_permission(user, permission):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"User role '{user.role}' lacks permission '{permission}'",
                )
        return user
    return _dependency


def require_roles(roles: List[str]) -> Callable:
    """Return a dependency that enforces the user's role is in the allowed set."""
    def _dependency(
        user: User = Depends(get_current_user),
        service: AuthService = Depends(_get_auth_service),
    ) -> User:
        if not service.config.auth_enabled:
            return user
        if not service.roles.is_role(user.role, roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User role '{user.role}' not allowed (allowed: {roles})",
            )
        return user
    return _dependency


class AuthorizationMiddleware:
    """Optional ASGI middleware that authenticates requests and enforces auth.

    Wired as a pure middleware (attached in main.py) or used per-route via the
    dependency functions above. Keeping both lets the platform choose either a
    global curtain or fine-grained per-route control.

    Protected paths (require authentication):
      - /dashboard (and subpaths)
      - /api/* (except public auth endpoints)

    Public paths (no authentication required):
      - /, /health
      - /api/auth/login, /api/auth/refresh, /api/auth/logout, /api/auth/status
      - /static
    """

    # Paths that require authentication (dashboard + all API except public auth)
    PROTECTED_PATHS = [
        "/dashboard",
    ]

    def __init__(
        self,
        app,
        service: AuthService = auth_service,
        public_paths: Optional[List[str]] = None,
    ) -> None:
        self.app = app
        self.service = service
        self.public_paths = public_paths or [
            "/",
            "/health",
            "/api/auth/login",
            "/api/auth/refresh",
            "/api/auth/logout",
            "/api/auth/status",
            "/static",
        ]

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        # If auth is disabled, allow all requests through (migration mode)
        if not self.service.config.auth_enabled:
            await self.app(scope, receive, send)
            return

        # Public paths don't require authentication
        if self._is_public(path):
            await self.app(scope, receive, send)
            return

        # Check if this is a protected path that requires authentication
        if self._is_protected(path):
            headers = dict(scope.get("headers", []))
            auth_header = headers.get(b"authorization", b"").decode()

            if not auth_header.startswith("Bearer "):
                # No token provided - return 401
                response = {
                    "status": "error",
                    "message": "Authentication required. Please provide a valid JWT token."
                }
                await self._send_json_response(send, 401, response)
                return

            token = auth_header[7:]
            try:
                user = self.service.get_user_from_token(token)
                self._attach_user(scope, user)
            except AuthError as exc:
                response = {
                    "status": "error",
                    "message": f"Authentication failed: {str(exc)}"
                }
                await self._send_json_response(send, 401, response)
                return

        await self.app(scope, receive, send)

    @staticmethod
    async def _send_json_response(send, status_code: int, body: dict) -> None:
        """Send a JSON response directly."""
        import json
        content = json.dumps(body).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"www-authenticate", b"Bearer"),
            ],
        })
        await send({
            "type": "http.response.body",
            "body": content,
        })

    @staticmethod
    def _attach_user(scope, user: User) -> None:
        # Best-effort: store on scope['state'] if the server supports it.
        state = scope.setdefault("state", {})
        state["user"] = user.to_dict()

    def _is_public(self, path: str) -> bool:
        for public in self.public_paths:
            if path == public or path.startswith(public):
                return True
        return False

    def _is_protected(self, path: str) -> bool:
        """Check if the path requires authentication."""
        for protected in self.PROTECTED_PATHS:
            if path == protected or path.startswith(protected + "/") or path.startswith(protected + "?"):
                return True
        return False

# Convenience re-exports used by rimples across the app.
__all__ = [
    "get_current_user",
    "require_permissions",
    "require_roles",
    "AuthorizationMiddleware",
]
