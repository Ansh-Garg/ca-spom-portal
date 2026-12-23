"""Role-based access control (RBAC), hierarchy, and safe path normalization."""
from __future__ import annotations

import posixpath
import urllib.parse
from typing import FrozenSet, Tuple

ROLES: Tuple[str, ...] = ("owner", "admin", "user")

ROLE_RANK: dict[str, int] = {
    "user": 1,
    "admin": 2,
    "owner": 3,
}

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


def can_manage(actor_role: str | None, target_role: str | None) -> bool:
    """Enforce strict hierarchy: owners manage admins & users; admins manage users only."""
    a = ROLE_RANK.get((actor_role or "user").strip().lower(), 0)
    t = ROLE_RANK.get((target_role or "user").strip().lower(), 0)
    if a < ROLE_RANK["admin"]:
        return False
    return a > t


def normalize_request_path(raw_path: str) -> str:
    """Canonicalize request path before security checks.

    Repeatedly percent-decodes, replaces backslashes, collapses '//',
    resolves '.' and '..', strips trailing slashes (except '/'), and lowercases.
    """
    p = (raw_path or "/").split("?", 1)[0].split("#", 1)[0]
    for _ in range(5):
        decoded = urllib.parse.unquote(p)
        if decoded == p:
            break
        p = decoded
    p = p.replace("\\", "/").replace("\x00", "")
    while "//" in p:
        p = p.replace("//", "/")
    if not p.startswith("/"):
        p = "/" + p
    p = posixpath.normpath(p)
    if not p.startswith("/"):
        p = "/" + p
    if len(p) > 1 and p.endswith("/"):
        p = p.rstrip("/")
    return p.lower()


def is_admin_file_path(normalized_path: str) -> bool:
    """Return True if a normalized path targets the Admin Console or its private assets."""
    p = normalized_path.lower()
    return (
        p == "/admin"
        or p.startswith("/admin/")
        or p in ("/admin.html", "/admin.js", "/admin.css", "/private_admin")
        or p.startswith("/private_admin/")
    )


def extract_client_ip(remote_addr: str | None, x_forwarded_for: str | None, trusted_proxy_hops: int = 0) -> str:
    """Return verified client IP using right-most trusted proxy hop.

    Never blindly trusts client-supplied leading X-Forwarded-For values.
    """
    fallback = (remote_addr or "127.0.0.1").strip() or "127.0.0.1"
    hops = max(0, int(trusted_proxy_hops or 0))
    if hops <= 0 or not x_forwarded_for:
        return fallback
    parts = [p.strip() for p in x_forwarded_for.split(",") if p.strip()]
    if not parts:
        return fallback
    idx = len(parts) - hops
    if idx < 0:
        return parts[0]
    return parts[idx]
