"""FastAPI authorization dependencies for the auth layer (Phase 9).

Thin re-export module so API routers can import from a single, stable location
(`from auth import require_permissions`) without depending on implementation
details. No logic here — all logic lives in `auth.middleware`.
"""
from __future__ import annotations

from auth.middleware import (
    get_current_user,
    require_permissions,
    require_roles,
)

__all__ = [
    "get_current_user",
    "require_permissions",
    "require_roles",
]
