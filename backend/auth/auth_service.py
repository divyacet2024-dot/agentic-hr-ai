"""AuthService for the Enterprise Authentication & Authorization layer (Phase 9).

Top-level orchestrator that composes the auth collaborators into one surface:
  - PasswordHasher : secure password hashing
  - JWTManager     : access-token encode/decode
  - SessionManager : refresh-token/session lifecycle
  - RoleManager    : RBAC authorization queries

Single responsibility (SOLID): orchestration ONLY. It has no HTTP/transport
concerns (those live in api/auth.py and middleware.py) and no business logic.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from auth.config import AuthConfig, auth_config
from auth.jwt_manager import ExpiredJWTError, JWTError, JWTManager, jwt_manager
from auth.models import Session, TokenPair, User
from auth.password_hasher import PasswordHasher, password_hasher
from auth.role_manager import RoleManager, role_manager
from auth.session_manager import SessionManager, session_manager


class AuthError(Exception):
    """Base auth error."""


class InvalidCredentialsError(AuthError):
    """Raised when login credentials are wrong."""


class UserNotFoundError(AuthError):
    """Raised when a user does not exist."""


class InvalidTokenError(AuthError):
    """Raised when a refresh/access token is invalid or expired."""


class PermissionDeniedError(AuthError):
    """Raised when a user lacks the required role/permission."""


class AuthService:
    """Orchestrates login, logout, refresh, and user management."""

    def __init__(
        self,
        config: Optional[AuthConfig] = None,
        hasher: Optional[PasswordHasher] = None,
        jwt: Optional[JWTManager] = None,
        sessions: Optional[SessionManager] = None,
        roles: Optional[RoleManager] = None,
        logger: Optional[logging.Logger] = None,
        user_store: Optional[Dict[str, User]] = None,
    ) -> None:
        self.config = config or auth_config
        self.hasher = hasher or password_hasher
        self.jwt = jwt or jwt_manager
        self.sessions = sessions or session_manager
        self.roles = roles or role_manager
        self.logger = logger or logging.getLogger(__name__)
        # In-memory user store (email -> User). Swap for a DB repository later.
        self._users: Dict[str, User] = user_store if user_store is not None else {}
        self._users_by_id: Dict[str, User] = {}

        if self.config.seed_default_admin:
            self.seed_default_admin()

    # ------------------------------------------------------------------ #
    # Authentication                                                      #
    # ------------------------------------------------------------------ #

    def authenticate(self, email: str, password: str) -> TokenPair:
        """Validate credentials and return a fresh token pair."""
        user = self.get_user_by_email(email)
        if user is None or not user.is_active:
            raise InvalidCredentialsError("Invalid email or password")

        if not self.hasher.verify_password(password, user.password_hash):
            raise InvalidCredentialsError("Invalid email or password")

        return self._issue_token_pair(user)

    def refresh(self, refresh_token: str) -> TokenPair:
        """Rotate a refresh token and issue a new access token."""
        session = self.sessions.rotate(refresh_token)
        if session is None:
            raise InvalidTokenError("Invalid or expired refresh token")

        user = self._users_by_id.get(session.user_id)
        if user is None or not user.is_active:
            raise InvalidTokenError("User account is not active")

        access_token = self.jwt.create_access_token(
            subject=user.user_id,
            role=user.role,
            email=user.email,
            name=user.name,
            tenant_id=user.tenant_id,
        )
        return TokenPair(
            access_token=access_token,
            refresh_token=session.refresh_token,
            expires_in=self.config.access_token_expiry_minutes * 60,
        )

    def logout(self, refresh_token: Optional[str]) -> bool:
        """Revoke a session by its refresh token."""
        if not refresh_token:
            return False
        return self.sessions.revoke(refresh_token)

    # ------------------------------------------------------------------ #
    # Token / user resolution                                             #
    # ------------------------------------------------------------------ #

    def verify_access_token(self, token: str) -> User:
        """Decode a JWT access token and resolve the user.

        Raises:
            InvalidTokenError if the token is invalid/expired or the user is gone.
        """
        try:
            claims = self.jwt.decode_token(token)
        except ExpiredJWTError as exc:
            raise InvalidTokenError(str(exc)) from exc
        except JWTError as exc:
            raise InvalidTokenError(str(exc)) from exc

        user = self._users_by_id.get(claims.get("sub", ""))
        if user is None or not user.is_active:
            raise InvalidTokenError("User account not found or inactive")
        return user

    def get_user_from_token(self, token: str) -> User:
        """Alias for verify_access_token (used by middleware)."""
        return self.verify_access_token(token)

    def has_permission(self, user: User, permission: str) -> bool:
        """Return True if the user's role has the permission."""
        return self.roles.has_permission(user.role, permission)

    def has_any_permission(self, user: User, permissions: List[str]) -> bool:
        """Return True if the user's role has any of the permissions."""
        return self.roles.has_any_permission(user.role, permissions)

    def enforce_permission(self, user: User, permission: str) -> None:
        """Raise PermissionDeniedError if the user lacks the permission."""
        if not self.has_permission(user, permission):
            raise PermissionDeniedError(
                f"User role '{user.role}' lacks permission '{permission}'"
            )

    def enforce_role(self, user: User, allowed_roles: List[str]) -> None:
        """Raise PermissionDeniedError if the user's role is not allowed."""
        if not self.roles.is_role(user.role, allowed_roles):
            raise PermissionDeniedError(
                f"User role '{user.role}' is not allowed (allowed: {allowed_roles})"
            )

    # ------------------------------------------------------------------ #
    # User management (admin)                                             #
    # ------------------------------------------------------------------ #

    def create_user(
        self,
        email: str,
        password: str,
        name: str,
        role: str = "recruiter",
        tenant_id: str = "default",
    ) -> User:
        """Create a new user. Raises ValueError if email/role invalid or taken."""
        email = (email or "").strip().lower()
        if not email or "@" not in email:
            raise ValueError("A valid email is required")
        if role not in self.roles.roles():
            raise ValueError(f"Unknown role '{role}'. Valid: {self.roles.roles()}")
        if email in self._users:
            raise ValueError("A user with this email already exists")

        user = User(
            user_id=str(uuid.uuid4()),
            email=email,
            password_hash=self.hasher.hash_password(password),
            name=name or email.split("@")[0],
            role=role,
            tenant_id=tenant_id,
        )
        self._users[email] = user
        self._users_by_id[user.user_id] = user
        return user

    def get_user_by_email(self, email: str) -> Optional[User]:
        return self._users.get((email or "").strip().lower())

    def get_user(self, user_id: str) -> Optional[User]:
        return self._users_by_id.get(user_id)

    def list_users(self) -> List[User]:
        return list(self._users.values())

    def update_user_role(self, user_id: str, role: str) -> Optional[User]:
        """Change a user's role (admin only)."""
        user = self._users_by_id.get(user_id)
        if user is None:
            return None
        if role not in self.roles.roles():
            raise ValueError(f"Unknown role '{role}'")
        user.role = role
        return user

    def deactivate_user(self, user_id: str) -> Optional[User]:
        """Deactivate a user and revoke all their sessions."""
        user = self._users_by_id.get(user_id)
        if user is None:
            return None
        user.is_active = False
        self.sessions.revoke_all_for_user(user_id)
        return user

    # ------------------------------------------------------------------ #
    # Status / helpers                                                    #
    # ------------------------------------------------------------------ #

    def seed_default_admin(self) -> Optional[User]:
        """Seed an administrator only when explicitly enabled with a secret."""
        if self.get_user_by_email(self.config.default_admin_email):
            return None
        if not self.config.default_admin_password:
            self.logger.warning(
                "Default admin seeding is enabled but DEFAULT_ADMIN_PASSWORD is empty."
            )
            return None
        try:
            admin = self.create_user(
                email=self.config.default_admin_email,
                password=self.config.default_admin_password,
                name=self.config.default_admin_name,
                role="admin",
            )
            self.logger.info("Seeded default admin: %s", admin.email)
            return admin
        except Exception as exc:  # pragma: no cover - defensive
            self.logger.warning("Could not seed default admin: %s", exc)
            return None

    def status(self) -> Dict[str, Any]:
        """Return a serializable auth status snapshot (no secrets)."""
        return {
            "auth_enabled": self.config.auth_enabled,
            "hashing_backend": self.hasher.backend,
            "jwt_algorithm": self.config.jwt_algorithm,
            "access_token_expiry_minutes": self.config.access_token_expiry_minutes,
            "refresh_token_expiry_days": self.config.refresh_token_expiry_days,
            "roles": self.roles.roles(),
            "role_permissions": self.roles.to_dict(),
            "sessions": self.sessions.summary(),
            "default_admin_seeded": self.get_user_by_email(self.config.default_admin_email) is not None,
        }

    # ------------------------------------------------------------------ #
    # Internal                                                            #
    # ------------------------------------------------------------------ #

    def _issue_token_pair(self, user: User) -> TokenPair:
        access_token = self.jwt.create_access_token(
            subject=user.user_id,
            role=user.role,
            email=user.email,
            name=user.name,
            tenant_id=user.tenant_id,
        )
        session = self.sessions.create_session(user.user_id)
        return TokenPair(
            access_token=access_token,
            refresh_token=session.refresh_token,
            expires_in=self.config.access_token_expiry_minutes * 60,
        )


# Module-level singleton.
auth_service = AuthService()
