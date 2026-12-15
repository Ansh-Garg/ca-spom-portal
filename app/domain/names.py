"""Display-name validation: a student's real-world identity, linked to their Guest ID / @handle."""
from __future__ import annotations

import re
import unicodedata
from typing import Optional, Tuple

NAME_MIN_LEN = 2
NAME_MAX_LEN = 50
_ALLOWED_PUNCT = frozenset(" .'\u2019-")  # space, dot, apostrophes, hyphen
RESERVED_NAMES = frozenset({
    "admin", "administrator", "root", "system", "support", "helpdesk", "help",
    "moderator", "staff", "official", "owner", "security", "prepledger", "icai", "spom",
})
_DOMAIN_LIKE = re.compile(r"\.(com|in|org|net|co|io|edu)\b", re.IGNORECASE)
_REPEATED_CHAR = re.compile(r"(.)\1{3,}")


def normalize_name(raw: object) -> str:
    """NFC-normalise, collapse repeated whitespace and trim."""
    text = unicodedata.normalize("NFC", str(raw or ""))
    return re.sub(r"\s+", " ", text).strip()


def validate_display_name(raw: object) -> Tuple[Optional[str], Optional[str]]:
    """Return (clean_name, error_message). Exactly one of the two is None.

    Rules: 2-50 characters; letters from any language (including combining marks such as
    Devanagari vowel signs), spaces, dots, apostrophes and hyphens only; must start with a
    letter; no digits, links, e-mail addresses or markup; not a reserved/impersonating name.
    """
    clean = normalize_name(raw)
    if not clean:
        return None, "Please enter your name."
    if len(clean) < NAME_MIN_LEN or len(clean) > NAME_MAX_LEN:
        return None, f"Name must be {NAME_MIN_LEN}-{NAME_MAX_LEN} characters."
    letters = 0
    for ch in clean:
        cat = unicodedata.category(ch)
        if cat.startswith("L"):
            letters += 1
        elif not (cat.startswith("M") or ch in _ALLOWED_PUNCT):
            return None, "Name can only contain letters, spaces, dots, apostrophes and hyphens."
    if letters < 2:
        return None, "Please enter your full name."
    if not unicodedata.category(clean[0]).startswith("L"):
        return None, "Name must start with a letter."
    if clean[-1] in "-'\u2019":
        return None, "Name cannot end with a hyphen or apostrophe."
    if re.search(r"[.'\u2019-]{2,}", clean):
        return None, "Name cannot contain repeated punctuation."
    if _REPEATED_CHAR.search(clean) or _DOMAIN_LIKE.search(clean):
        return None, "That does not look like a real name."
    squashed = re.sub(r"[^a-z]", "", clean.lower())
    if squashed in RESERVED_NAMES:
        return None, "That name is reserved. Please enter your own name."
    return clean, None
