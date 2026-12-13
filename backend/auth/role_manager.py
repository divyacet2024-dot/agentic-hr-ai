"""RoleManager for the Enterprise RBAC layer (Phase 9).

Central role → permission mapping. Authorization is enforced by checking whether
a user's role has the required permission(s) for a protected endpoint.

Single responsibility (SOLID): define the RBAC matrix and answer authorization
queries (no HTTP, no business logic).
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional

# Role → permission set. These map to the protected API groups:
#   recruitment.*  → Recruitment / Resume / Parser / Voice / Engagement / Offer APIs
#   analytics.*    → Analytics dashboard APIs
#   rag.*          → Knowledge Base (RAG) APIs
#   mcp.*          → MCP integration APIs
#   users.manage   → user administration (admin only)
ROLE_PERMISSIONS: Dict[str, List[str]] = {
    "admin": [
        "recruitment.run",
        "recruitment.manage",
        "analytics.view",
        "rag.query",
        "rag.manage",
        "mcp.call",
        "voice.use",
        "engagement.send",
        "documents.manage",
        "users.manage",
        "users.view",
        "internship_import.preview",
        "internship_import.confirm",
        "internship_integrations.view",
        "internship_integrations.sync",
        "candidate_profiles.view",
        "candidate_profiles.manage",
        "candidate_profiles.shortlist",
        "candidate_profiles.recruitment",
    ],
    "hr_manager": [
        "recruitment.run",
        "recruitment.manage",
        "analytics.view",
        "rag.query",
        "rag.manage",
        "mcp.call",
        "voice.use",
        "engagement.send",
        "documents.manage",
        "users.view",
        "internship_import.preview",
        "internship_import.confirm",
        "internship_integrations.view",
        "internship_integrations.sync",
        "candidate_profiles.view",
        "candidate_profiles.manage",
        "candidate_profiles.shortlist",
        "candidate_profiles.recruitment",
    ],
    "recruiter": [
        "recruitment.run",
        "analytics.view",
        "rag.query",
        "mcp.call",
        "voice.use",
        "engagement.send",
        "documents.manage",
    ],
}


class RoleManager:
    """Answers RBAC authorization queries against the role matrix."""

    def __init__(self, matrix: Optional[Dict[str, List[str]]] = None) -> None:
        self.matrix: Dict[str, List[str]] = matrix or ROLE_PERMISSIONS

    def roles(self) -> List[str]:
        """Return the list of known roles."""
        return list(self.matrix.keys())

    def permissions_for(self, role: str) -> List[str]:
        """Return the permission set for a role (empty for unknown roles)."""
        return list(self.matrix.get(role, []))

    def has_permission(self, role: str, permission: str) -> bool:
        """Return True if the role has the given permission."""
        return permission in self.matrix.get(role, [])

    def has_any_permission(self, role: str, permissions: Iterable[str]) -> bool:
        """Return True if the role has at least one of the given permissions."""
        role_perms = set(self.matrix.get(role, []))
        return bool(role_perms.intersection(permissions))

    def has_all_permissions(self, role: str, permissions: Iterable[str]) -> bool:
        """Return True if the role has all of the given permissions."""
        role_perms = set(self.matrix.get(role, []))
        return set(permissions).issubset(role_perms)

    def is_role(self, role: str, allowed_roles: Iterable[str]) -> bool:
        """Return True if role is in the allowed role list."""
        return role in set(allowed_roles)

    def to_dict(self) -> Dict[str, List[str]]:
        """Return a copy of the role matrix (for status/debug endpoints)."""
        return {role: list(perms) for role, perms in self.matrix.items()}


# Module-level singleton.
role_manager = RoleManager()
