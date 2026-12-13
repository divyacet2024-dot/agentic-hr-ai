"""Multi-tenant isolation primitives.

Every persisted row carries a ``tenant_id`` so that Company A can never read
Company B's candidates, jobs, interviews, or audit records. The active tenant is
resolved once per HTTP request and stored in a context variable, which lets
services scope their queries without threading a ``tenant_id`` argument through
every function signature.

The tenant is resolved from the ``tenant_id`` claim in a verified JWT. A
caller-controlled tenant header is never an identity source. Requests without
a tenant claim use ``DEFAULT_TENANT_ID`` only when strict tenancy is disabled.

Why a context variable rather than an explicit parameter: the platform has ~26
routers and dozens of services. Threading a tenant argument through all of them
would be a large, error-prone diff, and every forgotten call site becomes a data
leak. A context variable is set in exactly one place (the middleware) and is
correct for any code path that runs inside the request, including the
background threads started by ``asyncio.to_thread`` because contextvars are
copied into the default executor.

Set ``TENANCY_STRICT=true`` in production. In strict mode a request that cannot
prove which tenant it belongs to is rejected instead of silently falling back to
the shared default tenant.
"""
from __future__ import annotations

import logging
import os
from contextvars import ContextVar, Token
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request, status
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_TENANT_ID",
    "TENANT_CLAIM",
    "TENANT_HEADER",
    "TenantIsolationError",
    "TenantMiddleware",
    "TenantScoped",
    "assert_same_tenant",
    "get_current_tenant_id",
    "get_tenant_id",
    "require_tenant_id",
    "reset_current_tenant_id",
    "set_current_tenant_id",
    "tenancy_strict",
    "tenant_scoped",
]

#: Tenant used for single-tenant installs, local development, and rows that
#: predate the tenancy migration. Never a valid production tenant.
DEFAULT_TENANT_ID = "default"

#: Retained as a constant for compatibility; the header is not trusted.
TENANT_HEADER = "X-Tenant-Id"

#: JWT claim carrying the tenant the user authenticated into.
TENANT_CLAIM = "tenant_id"

_tenant_id: ContextVar[str] = ContextVar("tenant_id", default=DEFAULT_TENANT_ID)


# --------------------------------------------------------------------------- #
# Configuration                                                               #
# --------------------------------------------------------------------------- #


def tenancy_strict() -> bool:
    """Return True when a missing tenant must be rejected rather than defaulted."""
    return os.getenv("TENANCY_STRICT", "false").strip().lower() == "true"


# --------------------------------------------------------------------------- #
# Context variable access                                                     #
# --------------------------------------------------------------------------- #


def get_current_tenant_id() -> str:
    """Return the tenant id bound to the current execution context."""
    return _tenant_id.get()


def set_current_tenant_id(tenant_id: Optional[str]) -> Token:
    """Bind ``tenant_id`` to the current context and return a reset token."""
    return _tenant_id.set((tenant_id or "").strip() or DEFAULT_TENANT_ID)


def reset_current_tenant_id(token: Token) -> None:
    """Restore the previous tenant binding."""
    try:
        _tenant_id.reset(token)
    except ValueError:
        # Reset outside the originating context (e.g. a worker thread reused the
        # token); fall back to the default rather than leaking the previous
        # request's tenant into this one.
        _tenant_id.set(DEFAULT_TENANT_ID)


# --------------------------------------------------------------------------- #
# Errors and guards                                                           #
# --------------------------------------------------------------------------- #


class TenantIsolationError(Exception):
    """Raised when code attempts to touch a row owned by another tenant."""


def assert_same_tenant(row_tenant_id: Optional[str]) -> None:
    """Raise unless ``row_tenant_id`` matches the active tenant.

    Call this on any row loaded by primary key, because a primary-key lookup
    bypasses the ``tenant_id`` filter that list queries apply.
    """
    if row_tenant_id is None:
        # Legacy rows created before tenancy existed are visible to the default
        # tenant only; anything else would be a silent cross-tenant read.
        if get_current_tenant_id() != DEFAULT_TENANT_ID:
            raise TenantIsolationError("Row has no tenant assignment.")
        return
    if row_tenant_id != get_current_tenant_id():
        raise TenantIsolationError("Cross-tenant access is not permitted.")


def tenant_scoped(select_stmt: Any, model: Any) -> Any:
    """Apply the active tenant filter to a SQLAlchemy ``select()`` statement."""
    return select_stmt.where(model.tenant_id == get_current_tenant_id())


# --------------------------------------------------------------------------- #
# ORM mixin                                                                   #
# --------------------------------------------------------------------------- #


class TenantScoped:
    """Mixin adding the ``tenant_id`` column that isolates one company's rows.

    The default is a callable, so any row inserted while a tenant context is
    active is stamped automatically. That means existing service code keeps
    working without being rewritten to pass a tenant id explicitly.
    """

    tenant_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
        default=get_current_tenant_id,
        index=True,
    )


# --------------------------------------------------------------------------- #
# Middleware and FastAPI dependencies                                          #
# --------------------------------------------------------------------------- #


def _tenant_from_bearer(authorization: Optional[str]) -> Optional[str]:
    """Return the ``tenant_id`` claim from a Bearer token, or None.

    Every failure path returns None on purpose: this middleware only *resolves*
    the tenant. Rejecting a bad token is the authorization layer's job, and
    duplicating that decision here would risk locking out valid requests.
    """
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.strip().lower() != "bearer" or not token.strip():
        return None
    try:
        from auth.jwt_manager import jwt_manager

        claims: Dict[str, Any] = jwt_manager.decode_token(token.strip())
        claim = claims.get(TENANT_CLAIM)
        return str(claim).strip() if claim else None
    except Exception:
        return None


class TenantMiddleware:
    """Pure ASGI middleware that binds the request's tenant to a context var.

    Implemented as raw ASGI rather than ``BaseHTTPMiddleware`` because this
    application streams Server-Sent Events; the Starlette base class wraps the
    response in a task group that can buffer or truncate long-lived streams.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        tenant_id = self._resolve(scope)

        # Expose the resolved tenant on request.state for dependencies and logs.
        state = scope.setdefault("state", {})
        state["tenant_id"] = tenant_id

        token = set_current_tenant_id(tenant_id)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_tenant_id(token)

    def _resolve(self, scope: Dict[str, Any]) -> str:
        headers: Dict[str, str] = {}
        for raw_name, raw_value in scope.get("headers") or []:
            try:
                headers[raw_name.decode("latin-1").lower()] = raw_value.decode("latin-1")
            except Exception:  # pragma: no cover - malformed header bytes
                continue

        claim_tenant = _tenant_from_bearer(headers.get("authorization"))
        if claim_tenant:
            return claim_tenant

        return DEFAULT_TENANT_ID


def get_tenant_id(request: Request) -> str:
    """FastAPI dependency returning the tenant resolved for this request."""
    resolved = getattr(request.state, "tenant_id", None)
    if resolved:
        return str(resolved)
    return get_current_tenant_id()


def require_tenant_id(request: Request) -> str:
    """Dependency for endpoints that must not run without a real tenant.

    Use this on any route that returns or mutates tenant data. It fails closed
    when ``TENANCY_STRICT`` is enabled and the caller could not be attributed to
    a specific company.
    """
    tenant_id = get_tenant_id(request)
    if tenancy_strict() and tenant_id == DEFAULT_TENANT_ID:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "tenant_required",
                "message": "This request is not associated with a tenant.",
            },
        )
    return tenant_id
