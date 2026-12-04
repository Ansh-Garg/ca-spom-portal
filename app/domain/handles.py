"""Canonical @handle validation & look-alike protection."""
from __future__ import annotations

import re
from typing import Tuple

HANDLE_REGEX = re.compile(r"^[a-zA-Z0-9._-]{3,24}$")
RESERVED_HANDLES = frozenset({
    "admin", "administrator", "root", "system", "support", "help", "mod",
    "moderator", "staff", "official", "prepledger", "icai", "spom", "api",
    "null", "undefined", "default", "guest", "anonymous", "owner", "security",
})
LOOKALIKE_TRANS = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"})


def normalize_lookalike(text: str) -> str:
    """Normalize leetspeak digits so 'adm1n' or 'r00t' are caught as reserved."""
    return re.sub(r"[._-]+", "", text.lower()).translate(LOOKALIKE_TRANS)


def validate_handle(handle: str) -> Tuple[bool, str]:
    """Validate handle format, reserved words, and look-alikes."""
    clean = re.sub(r"^@+", "", (handle or "").strip())
    if not HANDLE_REGEX.match(clean):
        return False, "Handle must be 3-24 characters using letters, numbers, dots, underscores, or hyphens."
    if clean.startswith(".") or clean.endswith(".") or ".." in clean:
        return False, "Handle cannot start/end with a dot or contain consecutive dots."
    lower = clean.lower()
    if lower in RESERVED_HANDLES or normalize_lookalike(lower) in RESERVED_HANDLES:
        return False, "That handle is reserved."
    if lower.startswith("guest") and len(lower) > 5 and lower[5:].isdigit():
        return False, "Handles starting with 'guest' followed by digits are reserved."
    return True, ""
