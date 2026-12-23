"""Schema-introspected backup & authenticated encryption service (Item 6).

Uses Python stdlib only:
- Default export excludes secrets (password hashes, salts, TOTP secrets, backup/recovery codes, session/CSRF tokens).
- Optional full encrypted backup uses PBKDF2-HMAC-SHA256 + SHA-256 counter keystream + HMAC-SHA256 Encrypt-then-MAC.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timezone
from typing import Any, Iterator

import config

SECRET_COLUMNS: frozenset[str] = frozenset({
    "password_hash",
    "password_salt",
    "totp_secret",
    "totp_backup_codes_json",
    "totp_last_used_step",
    "code_hash",
    "token_hash",
    "csrf_token",
    "raw_token",
})

SECRET_ONLY_TABLES: frozenset[str] = frozenset({
    "sessions",
    "recovery_codes",
    "login_attempts",
})


def list_all_tables(cursor: Any) -> list[str]:
    """Introspect all base user tables across SQLite and PostgreSQL."""
    if config.IS_POSTGRES:
        cursor.execute("""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            ORDER BY table_name ASC
        """)
        return [str(dict(r)["table_name"]) for r in cursor.fetchall()]
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name ASC
    """)
    return [str(dict(r)["name"]) for r in cursor.fetchall()]


def redact_row(row: dict[str, Any]) -> dict[str, Any]:
    """Remove secret columns from a table row dictionary."""
    return {k: v for k, v in row.items() if k.lower() not in SECRET_COLUMNS}


def _derive_keys(passphrase: str, salt: bytes, iterations: int = 200_000) -> tuple[bytes, bytes]:
    dk = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, iterations, dklen=64)
    return dk[:32], dk[32:]


def _xor_keystream(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    block_idx = 0
    pos = 0
    while pos < len(data):
        stream = hashlib.sha256(enc_key + nonce + block_idx.to_bytes(8, "big")).digest()
        chunk = data[pos : pos + 32]
        for i, b in enumerate(chunk):
            out[pos + i] = b ^ stream[i]
        pos += len(chunk)
        block_idx += 1
    return bytes(out)


def encrypt_backup_bytes(plaintext: bytes, passphrase: str) -> bytes:
    """Encrypt backup bytes with Encrypt-then-MAC envelope JSON."""
    if not passphrase or len(passphrase) < 12:
        raise ValueError("Encryption passphrase must be at least 12 characters.")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(passphrase, salt)
    ct = _xor_keystream(plaintext, enc_key, nonce)
    tag = hmac.new(mac_key, salt + nonce + ct, hashlib.sha256).digest()
    env = {
        "format": "prepledger-enc-v1",
        "kdf": "pbkdf2-sha256",
        "iterations": 200_000,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
        "ciphertext": base64.b64encode(ct).decode("ascii"),
    }
    return json.dumps(env).encode("utf-8")


def decrypt_backup_bytes(envelope_bytes: bytes, passphrase: str) -> bytes:
    """Verify HMAC and decrypt a prepledger-enc-v1 envelope."""
    env = json.loads(envelope_bytes.decode("utf-8"))
    if env.get("format") != "prepledger-enc-v1":
        raise ValueError("Unsupported encrypted backup format.")
    salt = base64.b64decode(env["salt"])
    nonce = base64.b64decode(env["nonce"])
    tag = base64.b64decode(env["tag"])
    ct = base64.b64decode(env["ciphertext"])
    iters = int(env.get("iterations") or 200_000)
    enc_key, mac_key = _derive_keys(passphrase, salt, iterations=iters)
    expected = hmac.new(mac_key, salt + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Invalid passphrase or corrupted backup envelope.")
    return _xor_keystream(ct, enc_key, nonce)


def iter_backup_json_chunks(database_mod: Any, include_secrets: bool = False) -> Iterator[bytes]:
    """Stream full schema-introspected JSON backup without buffering whole DB in memory."""
    exported_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    yield (
        '{"format":"prepledger-backup-v2",'
        f'"exported_at":{json.dumps(exported_at)},'
        f'"redacted":{json.dumps(not include_secrets)},'
        '"tables":{'
    ).encode("utf-8")

    with database_mod.db_conn() as conn:
        cur = conn.cursor()
        tables = list_all_tables(cur)
        first_tbl = True
        for tbl in tables:
            if not include_secrets and tbl.lower() in SECRET_ONLY_TABLES:
                continue
            if not first_tbl:
                yield b","
            first_tbl = False
            yield f"{json.dumps(tbl)}:[".encode("utf-8")
            cur.execute(f'SELECT * FROM "{tbl}"' if config.IS_POSTGRES else f"SELECT * FROM [{tbl}]")
            first_row = True
            while True:
                batch = cur.fetchmany(200)
                if not batch:
                    break
                for r in batch:
                    d = dict(r)
                    if not include_secrets:
                        d = redact_row(d)
                    prefix = b"," if not first_row else b""
                    first_row = False
                    yield prefix + json.dumps(d, default=str, ensure_ascii=False).encode("utf-8")
            yield b"]"
    yield b"}}"


def build_backup_bytes(database_mod: Any, include_secrets: bool = False, passphrase: str = "") -> tuple[bytes, bool]:
    """Build either redacted plaintext JSON bytes or encrypted full backup envelope."""
    if include_secrets:
        if not passphrase or len(passphrase) < 12:
            raise ValueError("Passphrase of at least 12 characters is required for full encrypted backup.")
        raw = b"".join(iter_backup_json_chunks(database_mod, include_secrets=True))
        return encrypt_backup_bytes(raw, passphrase), True
    return b"".join(iter_backup_json_chunks(database_mod, include_secrets=False)), False
