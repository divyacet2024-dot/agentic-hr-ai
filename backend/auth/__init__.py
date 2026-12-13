"""Enterprise Authentication & Authorization package (Phase 9).

Exposes all auth collaborators as a single, stable public surface:
  - AuthService / auth_service        : orchestrator (login/logout/refresh/users)
  - JWTManager / jwt_manager          : access-token encode/decode
  - PasswordHasher / password_hasher  : bcrypt hashing
  - RoleManager / role_manager        : RBAC role→permission matrix
  - SessionManager / session_manager  : refresh-token/session lifecycle
  - AuthorizationMiddleware            : ASGI middleware wrapper
  - get_current_user / require_permissions / require_roles : FastAPI deps
"""
from __future__ import annotations

from auth.auth_service import (
    AuthError,
    AuthService,
    InvalidCredentialsError,
    InvalidTokenError,
    PermissionDeniedError,
    auth_service,
)
from auth.config import AuthConfig, auth_config
from auth.dependencies import get_current_user, require_permissions, require_roles
from auth.jwt_manager import ExpiredJWTError, JWTError, JWTManager, jwt_manager
from auth.middleware import AuthorizationMiddleware
from auth.models import Session, TokenPair, User
from auth.password_hasher import PasswordHasher, password_hasher
from auth.role_manager import RoleManager, role_manager
from auth.schemas import (
    LoginRequest,
    MeResponse,
    RefreshRequest,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRoleRequest,
)
from auth.session_manager import SessionManager, session_manager

__all__ = [
    # services
    "AuthService",
    "auth_service",
    "JWTManager",
    "jwt_manager",
    "PasswordHasher",
    "password_hasher",
    "RoleManager",
    "role_manager",
    "SessionManager",
    "session_manager",
    # config
    "AuthConfig",
    "auth_config",
    # middleware + deps
    "AuthorizationMiddleware",
    "get_current_user",
    "require_permissions",
    "require_roles",
    # models
    "User",
    "Session",
    "TokenPair",
    # schemas
    "LoginRequest",
    "TokenResponse",
    "RefreshRequest",
    "UserCreateRequest",
    "UserUpdateRoleRequest",
    "UserResponse",
    "MeResponse",
    # errors
    "AuthError",
    "InvalidCredentialsError",
    "InvalidTokenError",
    "PermissionDeniedError",
    "JWTError",
    "ExpiredJWTError",
]
