"""Shared HTTP input validation helpers (Item 7)."""
from __future__ import annotations

from typing import Any


def parse_int_param(
    raw: Any,
    default: int,
    min_val: int | None = None,
    max_val: int | None = None,
    name: str = "parameter",
) -> tuple[int | None, str | None]:
    """Parse an integer strictly within [min_val, max_val].

    Returns (value, None) on success or (None, short_error_message) on invalid input.
    """
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        val = int(default)
    elif isinstance(raw, bool):
        return None, f"Invalid {name}: expected an integer."
    else:
        try:
            if isinstance(raw, float) and not raw.is_integer():
                return None, f"Invalid {name}: expected an integer."
            val = int(str(raw).strip())
        except (ValueError, TypeError):
            return None, f"Invalid {name}: expected an integer."

    if min_val is not None and val < min_val:
        return None, f"Invalid {name}: must be at least {min_val}."
    if max_val is not None and val > max_val:
        return None, f"Invalid {name}: must be at most {max_val}."
    return val, None
