"""RFC 6238 TOTP (Time-based One-Time Password) using Python stdlib only."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse


def generate_totp_secret(length_bytes: int = 20) -> str:
    """Return a Base32-encoded TOTP secret without padding."""
    raw = secrets.token_bytes(length_bytes)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def build_otpauth_uri(secret: str, account_name: str, issuer: str = "PrepLedger") -> str:
    """Build standard otpauth://totp URI."""
    label = urllib.parse.quote(f"{issuer}:{account_name}")
    iss = urllib.parse.quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={iss}&algorithm=SHA1&digits=6&period=30"


def compute_totp_code(secret: str, for_time: int | None = None, step_seconds: int = 30, digits: int = 6) -> str:
    """Compute 6-digit RFC 6238 TOTP code."""
    padded = secret.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // step_seconds)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return f"{code_int:0{digits}d}"


def verify_totp_code(secret: str, code: str, window: int = 1, for_time: int | None = None) -> bool:
    """Constant-time verify TOTP code within +-window steps."""
    return verify_totp_code_step(secret, code, window=window, for_time=for_time) is not None


def verify_totp_code_step(secret: str, code: str, window: int = 1, for_time: int | None = None) -> int | None:
    """Return matched 30s time-step integer on valid TOTP code, else None (for anti-replay)."""
    clean = (code or "").strip().replace(" ", "")
    if len(clean) != 6 or not clean.isdigit():
        return None
    now_t = int(for_time if for_time is not None else time.time())
    base_step = now_t // 30
    for delta in range(-window, window + 1):
        step = base_step + delta
        expected = compute_totp_code(secret, for_time=step * 30)
        if hmac.compare_digest(clean, expected):
            return step
    return None
