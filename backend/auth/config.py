"""AuthConfig for the Enterprise Authentication & Authorization layer (Phase 9).

Central configuration singleton for JWT, session, and RBAC settings. All secrets
are read from environment variables; nothing sensitive is hard-coded.

Public surface:
  - AuthConfig          : configuration container
  - auth_config         : module-level singleton
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class AuthConfig:
    """Configuration for the auth pipeline (JWT + sessions + RBAC)."""

    # --- Master switch ---------------------------------------------------- #
    # When False, the AuthorizationMiddleware allows all requests through so
    # teams can migrate the platform without breaking existing tooling.
    # Defaults to True (enforce auth) in production.
    auth_enabled: bool = field(
        default_factory=lambda: os.getenv("AUTH_ENABLED", "true").lower() == "true"
    )

    # --- JWT (access token) --------------------------------------------- #
    jwt_secret: str = field(
        default_factory=lambda: os.getenv(
            "JWT_SECRET",
            # 48-byte dev-only default (>= the 32-byte minimum for HS256).
            "insecure-dev-secret-change-me-please-32-bytes-min",
        )
    )
    jwt_algorithm: str = field(default_factory=lambda: os.getenv("JWT_ALGORITHM", "HS256"))
    access_token_expiry_minutes: int = field(
        default_factory=lambda: int(os.getenv("ACCESS_TOKEN_EXPIRY_MINUTES", "15"))
    )
    jwt_issuer: str = field(default_factory=lambda: os.getenv("JWT_ISSUER", "recruitai"))
    jwt_audience: str = field(default_factory=lambda: os.getenv("JWT_AUDIENCE", "recruitai-api"))

    # --- Refresh token ---------------------------------------------------- #
    refresh_token_expiry_days: int = field(
        default_factory=lambda: int(os.getenv("REFRESH_TOKEN_EXPIRY_DAYS", "7"))
    )
    # When True, refresh tokens are also stored in an HTTP-only cookie.
    use_http_only_cookie: bool = field(
        default_factory=lambda: os.getenv("AUTH_HTTP_ONLY_COOKIE", "true").lower() == "true"
    )
    cookie_secure: bool = field(
        default_factory=lambda: os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true"
    )
    cookie_allowed_origins: List[str] = field(
        default_factory=lambda: [
            origin.strip().rstrip("/")
            for origin in os.getenv("AUTH_ALLOWED_ORIGINS", "http://localhost:3001").split(",")
            if origin.strip()
        ]
    )

    # --- Default Admin (development seed only) ---------------------------- #
    seed_default_admin: bool = field(
        default_factory=lambda: os.getenv("AUTH_SEED_ADMIN", "false").strip().lower() == "true"
    )
    default_admin_email: str = field(
        default_factory=lambda: os.getenv("DEFAULT_ADMIN_EMAIL", "demo@recruitai.com")
    )
    default_admin_password: str = field(
        default_factory=lambda: os.getenv("DEFAULT_ADMIN_PASSWORD", "")
    )
    default_admin_name: str = field(
        default_factory=lambda: os.getenv("DEFAULT_ADMIN_NAME", "Default Admin")
    )

    # --- Roles ------------------------------------------------------------ #
    # The set of roles recognized by the RBAC layer.
    roles: List[str] = field(
        default_factory=lambda: ["admin", "hr_manager", "recruiter"]
    )

    def to_dict(self) -> dict:
        """Return a serializable snapshot (no secrets) for logging/debug."""
        return {
            "auth_enabled": self.auth_enabled,
            "jwt_algorithm": self.jwt_algorithm,
            "access_token_expiry_minutes": self.access_token_expiry_minutes,
            "jwt_issuer": self.jwt_issuer,
            "refresh_token_expiry_days": self.refresh_token_expiry_days,
            "use_http_only_cookie": self.use_http_only_cookie,
            "cookie_secure": self.cookie_secure,
            "cookie_allowed_origins": self.cookie_allowed_origins,
            "seed_default_admin": self.seed_default_admin,
            "roles": self.roles,
            "jwt_secret_configured": self.jwt_secret != "insecure-dev-secret-change-me-please-32-bytes-min",
        }


# Module-level singleton so the whole app shares one auth configuration.
auth_config = AuthConfig()
