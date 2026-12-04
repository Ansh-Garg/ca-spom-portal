"""Role-based access control (RBAC) roles and permissions."""
from __future__ import annotations

from typing import FrozenSet, Tuple

ROLES: Tuple[str, ...] = ("owner", "admin", "user")

ALL_PERMISSIONS: FrozenSet[str] = frozenset({
    "users.view",
    "users.manage",
    "content.edit",
    "content.review",
    "reports.resolve",
    "analytics.view",
    "system.view",
    "system.manage",
    "plans.manage",
    "roles.manage",
    "audit.view",
})

ROLE_PERMISSIONS: dict[str, FrozenSet[str]] = {
    "owner": ALL_PERMISSIONS,
    "admin": ALL_PERMISSIONS - {"roles.manage"},
    "user": frozenset(),
}


def permissions_for_role(role: str | None) -> list[str]:
    """Return sorted permissions list for a role."""
    r = (role or "user").strip().lower()
    return sorted(ROLE_PERMISSIONS.get(r, frozenset()))


def has_permission(role: str | None, permission: str) -> bool:
    """Return True if role grants the requested permission."""
    r = (role or "user").strip().lower()
    return permission in ROLE_PERMISSIONS.get(r, frozenset())


def is_admin_role(role: str | None) -> bool:
    """Return True for owner or admin."""
    return (role or "user").strip().lower() in ("owner", "admin")
