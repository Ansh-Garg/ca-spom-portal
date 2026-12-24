"""Authentication, sessions, RBAC helpers, handles, passwords, TOTP, identities, and account merges."""
import sqlite3
import json
import os
import re
import shutil
import hashlib
import secrets
import random
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import config
from app.observability import metrics
from app.domain.mastery import compute_mastery as _domain_compute_mastery
from app.domain.handles import validate_handle as _domain_validate_handle
from app.domain.names import validate_display_name as _domain_validate_display_name
from app.domain.memory import update_memory_state as _domain_update_memory_state
from app.domain.diagnosis import (
    diagnose_weak_cause as _domain_diagnose_weak_cause,
    rank_needle_movers as _domain_rank_needle_movers,
)
from app.domain.item_analysis import analyze_question_item as _domain_analyze_question_item
from app.domain.readiness import compute_heatmap_mode as _domain_compute_heatmap_mode

from app.db.connection import (
    _utcnow,
    get_db_connection,
)

def _hash_token(raw_token):
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_session(user_id, ip_address="", user_agent="", remember_me=False):
    """Create a 256-bit opaque server-side session and return (raw_token, csrf_token, expires_at)."""
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    token_hash = _hash_token(raw_token)
    days = 30 if remember_me else 7
    expires_at = (_utcnow() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO sessions (token_hash, user_id, csrf_token, ip_address, user_agent, remember_me, expires_at, last_step_up_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    """, (token_hash, user_id, csrf_token, ip_address[:64], user_agent[:255], 1 if remember_me else 0, expires_at))
    conn.commit()
    conn.close()
    return raw_token, csrf_token, expires_at


def get_session_and_profile(raw_token):
    """Look up active session + user profile in 1 JOIN query; throttle last_seen_at writes to >5 min."""
    if not raw_token:
        return None, None
    token_hash = _hash_token(raw_token)
    now_dt = _utcnow()
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
        SELECT s.id AS _sess_id, s.user_id AS _sess_user_id, s.csrf_token AS _sess_csrf,
               s.remember_me AS _sess_rem, s.expires_at AS _sess_exp, s.last_seen_at AS _sess_seen,
               s.created_at AS _sess_created, s.last_step_up_at AS _sess_step_up,
               u.*
        FROM sessions s
        JOIN users u ON s.user_id = u.user_id
        WHERE s.token_hash = ? AND s.expires_at > ?
        """, (token_hash, now_str))
        row = cursor.fetchone()
        if not row:
            return None, None
        d = dict(row)
        if not d.get("is_active", 1) or d.get("is_suspended", 0):
            return None, None

        sess = {
            "id": d.pop("_sess_id"),
            "user_id": d.pop("_sess_user_id"),
            "csrf_token": d.pop("_sess_csrf"),
            "remember_me": d.pop("_sess_rem"),
            "expires_at": d.pop("_sess_exp"),
            "created_at": d.pop("_sess_created", None),
            "last_step_up_at": d.pop("_sess_step_up", None),
        }
        last_seen = d.pop("_sess_seen", None)
        role_val = (d.get("role") or "user").strip().lower()
        if role_val in ("owner", "admin"):
            idle_max_sec = config.ADMIN_SESSION_IDLE_MINUTES * 60
            abs_max_sec = config.ADMIN_SESSION_ABSOLUTE_HOURS * 3600
            if last_seen:
                try:
                    seen_dt = datetime.strptime(str(last_seen)[:19], "%Y-%m-%d %H:%M:%S")
                    if (now_dt - seen_dt).total_seconds() > idle_max_sec:
                        return None, None
                except ValueError:
                    pass
            if sess.get("created_at"):
                try:
                    cr_dt = datetime.strptime(str(sess["created_at"])[:19], "%Y-%m-%d %H:%M:%S")
                    if (now_dt - cr_dt).total_seconds() > abs_max_sec:
                        return None, None
                except ValueError:
                    pass
        should_touch = True
        if last_seen:
            try:
                seen_dt = datetime.strptime(str(last_seen)[:19], "%Y-%m-%d %H:%M:%S")
                if (now_dt - seen_dt).total_seconds() < 300:
                    should_touch = False
            except ValueError:
                pass
        if should_touch:
            cursor.execute("UPDATE sessions SET last_seen_at = CURRENT_TIMESTAMP WHERE id = ?", (sess["id"],))
            conn.commit()
        profile = _format_user_row(d)
        return sess, profile
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_session_by_token(raw_token):
    """Look up an active session by raw token."""
    sess, _ = get_session_and_profile(raw_token)
    return sess


def revoke_session(raw_token):
    if not raw_token:
        return False
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(raw_token),))
    conn.commit()
    conn.close()
    return True


def revoke_all_sessions(user_id):
    if not user_id:
        return False
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    return True


def check_rate_limit(key, max_attempts=5):
    """Return (allowed: bool, retry_after_seconds: int)."""
    now = _utcnow()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT fail_count, locked_until FROM login_attempts WHERE key = ?", (key,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return True, 0
    locked_until = row["locked_until"]
    if locked_until:
        try:
            lock_dt = datetime.strptime(str(locked_until)[:19], "%Y-%m-%d %H:%M:%S")
            if lock_dt > now:
                return False, int((lock_dt - now).total_seconds())
        except ValueError:
            pass
    return True, 0


def record_auth_attempt(key, kind="login", success=False, max_attempts=5, lock_minutes=15):
    """Record a login/handle/recovery attempt and apply exponential/15m lock on repeated failures."""
    conn = get_db_connection()
    cursor = conn.cursor()
    if success:
        cursor.execute("DELETE FROM login_attempts WHERE key = ?", (key,))
        conn.commit()
        conn.close()
        return

    cursor.execute("SELECT fail_count FROM login_attempts WHERE key = ?", (key,))
    row = cursor.fetchone()
    new_count = (row["fail_count"] if row else 0) + 1
    locked_until = None
    if new_count >= max_attempts:
        locked_until = (_utcnow() + timedelta(minutes=lock_minutes)).strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute("""
    INSERT INTO login_attempts (key, kind, fail_count, locked_until, updated_at)
    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(key) DO UPDATE SET
        fail_count = excluded.fail_count,
        locked_until = excluded.locked_until,
        updated_at = CURRENT_TIMESTAMP
    """, (key, kind, new_count, locked_until))
    conn.commit()
    conn.close()


def log_auth_event(user_id, event_type, ip_address="", user_agent="", metadata=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO auth_audit_logs (user_id, event_type, ip_address, user_agent, metadata_json)
    VALUES (?, ?, ?, ?, ?)
    """, (user_id, event_type, ip_address[:64], user_agent[:255], json.dumps(metadata or {})))
    conn.commit()
    conn.close()


RESERVED_HANDLES = {
    "admin", "administrator", "root", "support", "help", "api", "login", "logout",
    "signup", "settings", "me", "null", "undefined", "icai", "ca", "official",
    "moderator", "system", "guest", "prepledger", "privacy", "terms", "contact",
    "choose-id", "recover", "profile", "health", "healthz"
}


COMMON_PASSWORDS = {
    "password", "12345678", "123456789", "1234567890", "qwerty123", "admin123",
    "letmein", "welcome1", "password1", "iloveyou", "sunshine", "princess",
    "football", "baseball", "charlie1", "donald12", "qwertyui"
}


def _normalize_lookalike(text):
    trans = str.maketrans({"1": "i", "0": "o", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
    return re.sub(r'[._-]+', '', text.lower().translate(trans))


def validate_handle(handle):
    """Validate handle rules: 3-24 chars, starts with alnum, no consecutive separators, not reserved/email/URL."""
    h = (handle or "").strip()
    if len(h) < 3 or len(h) > 24:
        return False, "Handle must be between 3 and 24 characters."
    if "@" in h or "://" in h or h.lower().startswith("www."):
        return False, "Handle cannot look like an email address or URL."
    if not h[0].isalnum():
        return False, "Handle must start with a letter or digit."
    if h[-1] in "._-":
        return False, "Handle cannot end with '.', '_', or '-'."
    if not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]{1,22}[A-Za-z0-9]$', h):
        return False, "Handle may only contain letters, digits, '.', '_', and '-'."
    if ".." in h or "__" in h or "--" in h:
        return False, "Handle cannot contain consecutive '.', '_', or '-'."
    lower = h.lower()
    norm = _normalize_lookalike(h)
    if lower in RESERVED_HANDLES or norm in RESERVED_HANDLES:
        return False, "This handle is reserved and cannot be claimed."
    return True, ""


def _is_handle_taken(cursor, handle_lower, exclude_user_id=None):
    if exclude_user_id:
        cursor.execute(
            "SELECT 1 FROM users WHERE (LOWER(handle_lower) = ? OR LOWER(username) = ?) AND user_id != ?",
            (handle_lower, handle_lower, exclude_user_id)
        )
    else:
        cursor.execute(
            "SELECT 1 FROM users WHERE LOWER(handle_lower) = ? OR LOWER(username) = ?",
            (handle_lower, handle_lower)
        )
    if cursor.fetchone():
        return True
    now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "SELECT 1 FROM handle_history WHERE old_handle_lower = ? AND available_after > ?",
        (handle_lower, now_str)
    )
    return bool(cursor.fetchone())


def check_handle_availability(handle, exclude_user_id=None):
    """Return {status, reason, suggestions} for live debounced availability checks."""
    h = re.sub(r'^@+', '', (handle or "").strip())
    ok, reason = validate_handle(h)
    if not ok:
        status = "reserved" if "reserved" in reason.lower() else "invalid"
        return {"status": status, "reason": reason, "suggestions": []}

    lower = h.lower()
    conn = get_db_connection()
    cursor = conn.cursor()
    taken = _is_handle_taken(cursor, lower, exclude_user_id=exclude_user_id)
    if not taken:
        conn.close()
        return {"status": "available", "reason": "Handle is available.", "suggestions": []}

    suggestions = []
    candidates = [
        f"{h[:19]}_{random.randint(10, 99)}",
        f"{h[:18]}.{random.randint(100, 999)}",
        h.replace("_", "-") if "_" in h else f"{h[:19]}-ca"
    ]
    for cand in candidates:
        c_ok, _ = validate_handle(cand)
        if c_ok and not _is_handle_taken(cursor, cand.lower(), exclude_user_id=exclude_user_id):
            suggestions.append(cand)
    conn.close()
    return {
        "status": "taken",
        "reason": f"@{h} is already taken.",
        "suggestions": suggestions[:3]
    }


def _format_user_row(row):
    """Convert a users DB row to a safe public profile dict (never exposing secrets)."""
    d = dict(row)
    pw_hash = d.pop('password_hash', None)
    d.pop('totp_secret', None)
    d.pop('totp_backup_codes_json', None)
    d.pop('totp_last_used_step', None)
    d['has_password'] = bool(pw_hash)
    d['totp_enabled'] = bool(d.get('totp_enabled'))
    d['must_reset_password'] = bool(d.get('must_reset_password'))
    d['is_internal'] = bool(d.get('is_internal'))
    d['is_suspended'] = bool(d.get('is_suspended'))
    if not d.get('handle') and d.get('username'):
        d['handle'] = d['username']
    if not d.get('username') and d.get('handle'):
        d['username'] = d['handle']
    if not d.get('handle'):
        d['handle'] = d['user_id']
        d['username'] = d['user_id']
    if not d.get('display_name') and d.get('name'):
        d['display_name'] = d['name']
    if d.get('display_name'):
        d['name'] = d['display_name']
    return d


def hash_password(password):
    """Hash a password using salted PBKDF2-HMAC-SHA256 (>= 600,000 iterations)."""
    salt = secrets.token_hex(16)
    iters = 600_000
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), iters)
    return f"pbkdf2${iters}${salt}${dk.hex()}"


def verify_password(password, stored_hash):
    """Verify plaintext password against stored 600k (or legacy 100k) PBKDF2-HMAC-SHA256 hash."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split('$')
    if len(parts) == 4 and parts[0] == 'pbkdf2':
        iters = int(parts[1])
        salt, hex_dk = parts[2], parts[3]
    elif len(parts) == 2:
        iters = 100_000
        salt, hex_dk = parts[0], parts[1]
    else:
        return False
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), iters)
    return secrets.compare_digest(dk.hex(), hex_dk)


def validate_password_strength(password, handle_or_id=""):
    pw = password or ""
    if len(pw) < 8:
        return False, "Password must be at least 8 characters long."
    if pw.lower() in COMMON_PASSWORDS:
        return False, "This password is too common. Please choose a stronger one."
    if handle_or_id and pw.lower() == handle_or_id.lower():
        return False, "Password cannot be the same as your ID or handle."
    return True, ""


def generate_recovery_codes(user_id, count=8):
    """Generate 8 one-time recovery codes, store SHA-256 hashes, and return plaintext codes once."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
    codes = []
    for _ in range(count):
        raw = f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
        code_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        cursor.execute("INSERT INTO recovery_codes (user_id, code_hash) VALUES (?, ?)", (user_id, code_hash))
        codes.append(raw)
    conn.commit()
    conn.close()
    return codes


def recover_password_with_code(identifier, recovery_code, new_password):
    """Verify one-time recovery code, set new password, and revoke all sessions."""
    clean_id = re.sub(r'^@+', '', (identifier or '').strip()).lower()
    clean_code = (recovery_code or '').strip().upper()
    if not clean_id or not clean_code:
        return False, "ID and recovery code are required."

    ok_pw, pw_err = validate_password_strength(new_password, clean_id)
    if not ok_pw:
        return False, pw_err

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT user_id FROM users WHERE LOWER(user_id) = ? OR LOWER(handle_lower) = ? OR LOWER(username) = ?",
        (clean_id, clean_id, clean_id)
    )
    user_row = cursor.fetchone()
    if not user_row:
        conn.close()
        return False, "Invalid ID or recovery code."

    uid = user_row['user_id']
    code_hash = hashlib.sha256(clean_code.encode("utf-8")).hexdigest()
    cursor.execute(
        "SELECT id FROM recovery_codes WHERE user_id = ? AND code_hash = ? AND used_at IS NULL",
        (uid, code_hash)
    )
    rc_row = cursor.fetchone()
    if not rc_row:
        conn.close()
        return False, "Invalid or already used recovery code."

    pw_hash = hash_password(new_password)
    cursor.execute("UPDATE recovery_codes SET used_at = CURRENT_TIMESTAMP WHERE id = ?", (rc_row['id'],))
    cursor.execute("UPDATE users SET password_hash = ? WHERE user_id = ?", (pw_hash, uid))
    cursor.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
    conn.commit()
    conn.close()
    log_auth_event(uid, "password_recovered")
    return True, "Password reset successfully. Please log in with your new password."


def _role_for_google_email(email="", email_verified=False):
    """Grant owner/admin ONLY when verified Google email is listed in ADMIN_EMAILS."""
    clean = (email or "").strip().lower()
    if not email_verified or not clean or not config.ADMIN_EMAILS:
        return "user"
    if clean == config.ADMIN_EMAILS[0]:
        return "owner"
    if clean in config.ADMIN_EMAILS:
        return "admin"
    return "user"


def generate_unique_guest_id(conn=None):
    """Generate a unique guest##### ID (e.g. guest48291)."""
    own_conn = conn is None
    if own_conn:
        conn = get_db_connection()
    cursor = conn.cursor()
    for _ in range(50):
        digits = f"{random.randint(10000, 99999)}"
        candidate = f"guest{digits}"
        cursor.execute("SELECT 1 FROM users WHERE user_id = ? OR LOWER(username) = LOWER(?)", (candidate, candidate))
        if not cursor.fetchone():
            if own_conn:
                conn.close()
            return candidate
    # Fallback to 7 digits if 5-digit space ever gets crowded
    candidate = f"guest{random.randint(1000000, 9999999)}"
    if own_conn:
        conn.close()
    return candidate


def generate_unique_username(name="", email="", conn=None):
    """Generate a Discord/LinkedIn-style unique lowercase handle (a-z0-9_)."""
    raw = (name or '').strip()
    if not raw and email:
        raw = email.split('@', 1)[0]
    base = re.sub(r'[^a-z0-9_]+', '_', raw.lower()).strip('_')
    if len(base) < 3:
        base = f"ca_{base}" if base else "spom_user"
    base = base[:18].strip('_') or "spom_user"

    own_conn = conn is None
    if own_conn:
        conn = get_db_connection()
    cursor = conn.cursor()

    candidate = base
    cursor.execute("SELECT 1 FROM users WHERE LOWER(username) = LOWER(?)", (candidate,))
    if not cursor.fetchone():
        if own_conn:
            conn.close()
        return candidate

    for _ in range(40):
        suffix = random.randint(10, 9999)
        candidate = f"{base[:18]}_{suffix}"
        cursor.execute("SELECT 1 FROM users WHERE LOWER(username) = LOWER(?)", (candidate,))
        if not cursor.fetchone():
            if own_conn:
                conn.close()
            return candidate

    candidate = f"{base[:12]}_{secrets.token_hex(3)}"
    if own_conn:
        conn.close()
    return candidate


def upsert_google_user(google_sub, email="", name="", picture="", email_verified=True):
    """Create or update a Google-authenticated user profile. First-time users get needs_handle=True."""
    clean_sub = ''.join(c for c in str(google_sub) if c.isalnum() or c in '-_')[:58]
    user_id = f"g_{clean_sub}"
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # Check if this Google sub is already linked to an existing account (e.g., upgraded guest)
        cursor.execute("SELECT user_id FROM identities WHERE provider = 'google' AND provider_subject = ?", (clean_sub,))
        id_row = cursor.fetchone()
        if id_row and id_row['user_id']:
            user_id = id_row['user_id']

        cursor.execute("SELECT user_id, handle, handle_lower, role FROM users WHERE user_id = ?", (user_id,))
        existing = cursor.fetchone()
        email_role = _role_for_google_email(email, email_verified)
        is_internal_flag = 1 if email_role in ("owner", "admin") else 0

        if existing:
            ex_role = (existing['role'] or 'user').lower()
            new_role = email_role if email_role in ("owner", "admin") else ex_role
            cursor.execute("""
            UPDATE users
            SET auth_type = CASE WHEN password_hash IS NOT NULL THEN 'both' ELSE 'google' END,
                email = ?, email_verified = ?, name = ?, display_name = COALESCE(display_name, ?),
                picture = ?, avatar_url = ?, role = ?, is_internal = CASE WHEN ? = 1 THEN 1 ELSE COALESCE(is_internal, 0) END,
                last_login_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """, (email, 1 if email_verified else 0, name, name, picture, picture, new_role, is_internal_flag, user_id))
        else:
            cursor.execute("""
            INSERT INTO users (user_id, auth_type, google_sub, email, email_verified, name, display_name, picture, avatar_url, role, is_internal, last_login_at)
            VALUES (?, 'google', ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (user_id, clean_sub, email, 1 if email_verified else 0, name, name, picture, picture, email_role, is_internal_flag))

        cursor.execute("""
            INSERT INTO identities (user_id, provider, provider_subject, email, email_verified, is_primary, last_used_at)
            VALUES (?, 'google', ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT (provider, provider_subject) DO UPDATE SET
                email = excluded.email,
                email_verified = excluded.email_verified,
                last_used_at = CURRENT_TIMESTAMP
        """, (user_id, clean_sub, email, 1 if email_verified else 0))

        conn.commit()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        suggested = generate_unique_username(name=name, email=email, conn=conn) if not (row and row['handle']) else None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    prof = _format_user_row(row) if row else {
        "user_id": user_id, "auth_type": "google", "email": email, "name": name, "picture": picture, "has_password": False
    }
    prof["needs_handle"] = not bool(row and row['handle'])
    if suggested:
        prof["suggested_handle"] = suggested
    return prof


GUEST_ID_PATTERN = re.compile(r"^guest\d{5,7}$", re.IGNORECASE)


ID_TAKEN_MSG = "That ID is already taken. Press Shuffle to get another one."


def validate_display_name(raw):
    """Validate a student's name. Returns (clean_name, error_message)."""
    return _domain_validate_display_name(raw)


def create_guest_account(password=None, custom_id=None, name=None):
    """Create a NEW guest account (always role='user'). Never touches an existing account.

    name: a validated display name (the student's real-world identity). When omitted (legacy
    callers only) the placeholder "Guest Student" is stored.
    Raises ValueError with a user-friendly message if the name or ID is invalid or taken.
    """
    if name is None:
        clean_name = "Guest Student"
    else:
        clean_name, name_err = validate_display_name(name)
        if name_err:
            raise ValueError(name_err)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        if custom_id:
            user_id = str(custom_id).strip()
            if not GUEST_ID_PATTERN.match(user_id):
                ok_handle, reason = validate_handle(user_id)
                if not ok_handle:
                    raise ValueError(reason)
            cursor.execute(
                "SELECT 1 FROM users WHERE user_id = ? OR handle_lower = ? OR LOWER(username) = ?",
                (user_id, user_id.lower(), user_id.lower()),
            )
            if cursor.fetchone():
                raise ValueError(ID_TAKEN_MSG)
        else:
            user_id = generate_unique_guest_id(conn=conn)

        pw_hash = hash_password(password) if password else None
        try:
            # Plain INSERT (no upsert): a duplicate ID must fail, never overwrite another account.
            cursor.execute("""
            INSERT INTO users (user_id, username, handle, handle_lower, auth_type, password_hash, name, display_name, role, last_login_at)
            VALUES (?, ?, ?, ?, 'guest', ?, ?, ?, 'user', CURRENT_TIMESTAMP)
            """, (user_id, user_id, user_id, user_id.lower(), pw_hash, clean_name, clean_name))
            if pw_hash:
                cursor.execute("""
                    INSERT INTO identities (user_id, provider, provider_subject, is_primary, last_used_at)
                    VALUES (?, 'password', ?, 1, CURRENT_TIMESTAMP)
                    ON CONFLICT (provider, provider_subject) DO NOTHING
                """, (user_id, user_id))
            conn.commit()
        except Exception as e:
            conn.rollback()
            msg = str(e).lower()
            if "unique" in msg or "duplicate" in msg or "constraint" in msg:
                raise ValueError(ID_TAKEN_MSG)
            raise
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        return _format_user_row(cursor.fetchone())
    finally:
        conn.close()


def update_display_name(user_id, name):
    """Change a signed-in user's display name. Returns (profile, error_message)."""
    clean, err = validate_display_name(name)
    if err:
        return None, err
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name, display_name FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            return None, "Account not found."
        old = row["display_name"] or row["name"]
        cursor.execute("UPDATE users SET name = ?, display_name = ? WHERE user_id = ?", (clean, clean, user_id))
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        prof = _format_user_row(cursor.fetchone())
    finally:
        conn.close()
    log_auth_event(user_id, "display_name_changed", metadata={"old": old, "new": clean})
    return prof, None


def claim_handle_atomic(user_id, new_handle, enforce_cooldown=True):
    """Atomically claim or change a unique handle. Returns (profile, error_msg)."""
    clean = re.sub(r'^@+', '', (new_handle or '').strip())
    ok, reason = validate_handle(clean)
    if not ok:
        return None, reason

    lower = clean.lower()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user_row = cursor.fetchone()
    if not user_row:
        conn.close()
        return None, "Account not found."

    old_handle = user_row['handle']
    old_lower = user_row['handle_lower']
    if old_lower == lower:
        # Case-only update is always allowed
        cursor.execute("UPDATE users SET handle = ?, username = ? WHERE user_id = ?", (clean, clean, user_id))
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        prof = _format_user_row(cursor.fetchone())
        conn.close()
        return prof, None

    if enforce_cooldown and old_handle and user_row['handle_changed_at']:
        try:
            changed_dt = datetime.strptime(str(user_row['handle_changed_at'])[:19], "%Y-%m-%d %H:%M:%S")
            if (_utcnow() - changed_dt).days < 30:
                days_left = 30 - (_utcnow() - changed_dt).days
                conn.close()
                return None, f"You can change your handle once every 30 days ({days_left} day(s) remaining)."
        except ValueError:
            pass

    # Check 30-day cool-down in handle_history
    now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "SELECT 1 FROM handle_history WHERE old_handle_lower = ? AND available_after > ? AND user_id != ?",
        (lower, now_str, user_id)
    )
    if cursor.fetchone():
        conn.close()
        return None, f"@{clean} is in a 30-day cool-down period and cannot be claimed yet."

    try:
        cursor.execute(
            "UPDATE users SET handle = ?, handle_lower = ?, username = ?, handle_changed_at = CURRENT_TIMESTAMP WHERE user_id = ?",
            (clean, lower, clean, user_id)
        )
        if old_handle and old_lower:
            avail_after = (_utcnow() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                "INSERT INTO handle_history (user_id, old_handle, old_handle_lower, available_after) VALUES (?, ?, ?, ?)",
                (user_id, old_handle, old_lower, avail_after)
            )
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        if "unique" in str(e).lower() or "constraint" in str(e).lower():
            return None, f"@{clean} is already taken."
        return None, "Could not claim handle. Please try another."

    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    prof = _format_user_row(cursor.fetchone())
    conn.close()
    log_auth_event(user_id, "handle_changed", metadata={"old": old_handle, "new": clean})
    return prof, None


def upsert_guest_user(user_id, name="Guest Student"):
    """Ensure a guest profile row exists and return it."""
    if not user_id or user_id == 'default':
        return {"user_id": "default", "username": "default", "auth_type": "guest", "email": None, "name": "Guest Student", "picture": None, "has_password": False}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = cur.fetchone()
    finally:
        conn.close()
    if row:
        return _format_user_row(row)
    return create_guest_account(password=None, custom_id=user_id, name=name if name and name != "Guest Student" else None)


def set_user_password(user_id, new_password):
    """Set or update a user's password."""
    if not user_id or user_id == 'default':
        return None
    pw_hash = hash_password(new_password)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,))
    if not cursor.fetchone():
        auth_type = 'google' if user_id.startswith('g_') else 'guest'
        cursor.execute("INSERT INTO users (user_id, username, auth_type, password_hash, name) VALUES (?, ?, ?, ?, ?)",
                       (user_id, user_id, auth_type, pw_hash, "Guest Student" if auth_type == 'guest' else "Google User"))
    else:
        cursor.execute("UPDATE users SET password_hash = ?, must_reset_password = 0 WHERE user_id = ?", (pw_hash, user_id))
    conn.commit()
    cursor.execute("SELECT user_id, username, handle, auth_type, role, password_hash, email, name, display_name, picture, must_reset_password, totp_enabled, is_internal, is_suspended, created_at, last_login_at FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return _format_user_row(row) if row else None


def update_username(user_id, new_username):
    """Update unique @username (Discord/LinkedIn style). Returns (profile, error_msg)."""
    clean = re.sub(r'^@+', '', (new_username or '').strip().lower())
    if not re.match(r'^[a-z0-9_.]{3,24}$', clean):
        return None, "Username must be 3–24 characters using lowercase letters, numbers, underscores, or dots."
    if clean.startswith('guest') and len(clean) > 5 and clean[5:].isdigit():
        return None, "Usernames starting with 'guest' + digits are reserved for Guest IDs."

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users WHERE LOWER(username) = LOWER(?) AND user_id != ?", (clean, user_id))
    if cursor.fetchone():
        conn.close()
        return None, f"@{clean} is already taken. Please try another username."

    cursor.execute("UPDATE users SET username = ? WHERE user_id = ?", (clean, user_id))
    conn.commit()
    cursor.execute("SELECT user_id, username, auth_type, password_hash, email, name, picture, created_at, last_login_at FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None, "Account not found."
    return _format_user_row(row), None


def login_with_credentials(identifier, password):
    """Authenticate by user_id or @username/@handle + password. Returns (profile, error_msg)."""
    clean_id = re.sub(r'^@+', '', (identifier or '').strip())
    if not clean_id:
        return None, "Please enter your Guest ID or @username."

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT *
               FROM users
               WHERE user_id = ? OR LOWER(username) = LOWER(?) OR handle_lower = LOWER(?)""",
            (clean_id, clean_id, clean_id)
        )
        row = cursor.fetchone()
        if not row:
            return None, "No account found with that Guest ID or @username."
        if row.get('is_suspended') if isinstance(row, dict) else (row['is_suspended'] if 'is_suspended' in row.keys() else 0):
            return None, "account_suspended"
        if not row['is_active']:
            return None, "This account is deactivated."

        pw_hash = row['password_hash']
        if not pw_hash:
            return None, "Passwordless guest login is disabled. Please sign in with your password or create a new account."

        if not password or not verify_password(password, pw_hash):
            return None, "Incorrect password. Please try again."

        cursor.execute("UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE user_id = ?", (row['user_id'],))
        conn.commit()
        return _format_user_row(row), None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_user_profile(user_id):
    """Fetch user profile for either Google or Guest session."""
    if not user_id or user_id == 'default':
        return {"user_id": "default", "username": "default", "auth_type": "guest", "email": None, "name": "Guest Student", "picture": None, "has_password": False, "role": "user", "is_active": 1}
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if row:
            return _format_user_row(row)
        return {
            "user_id": user_id,
            "username": user_id,
            "auth_type": "google" if user_id.startswith("g_") else "guest",
            "email": None,
            "name": "Google User" if user_id.startswith("g_") else "Guest Student",
            "picture": None,
            "has_password": False,
            "role": "user",
            "is_active": 1
        }
    finally:
        conn.close()


def migrate_guest_progress(from_user_id, to_user_id):
    """Merge guest workspace progress into an authenticated user account without losing existing target progress."""
    if not from_user_id or not to_user_id or from_user_id == to_user_id or from_user_id == 'default':
        return False
    # Never allow migrating FROM a Google account into another account automatically
    if from_user_id.startswith("g_"):
        return False

    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Attempts: move all attempts
    cursor.execute("UPDATE attempts SET user_id = ? WHERE user_id = ?", (to_user_id, from_user_id))

    # 2. Bookmarks: insert non-conflicting
    cursor.execute("""
    INSERT OR IGNORE INTO bookmarks (user_id, mcq_id, notes, created_at)
    SELECT ?, mcq_id, notes, created_at FROM bookmarks WHERE user_id = ?
    """, (to_user_id, from_user_id))
    cursor.execute("DELETE FROM bookmarks WHERE user_id = ?", (from_user_id,))

    # 3. Mistakes Book: merge counts cleanly
    cursor.execute("""
    INSERT INTO mistakes_book (user_id, mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status, notes)
    SELECT ?, mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status, notes
    FROM mistakes_book WHERE user_id = ?
    ON CONFLICT(user_id, mcq_id) DO UPDATE SET
        incorrect_count = mistakes_book.incorrect_count + excluded.incorrect_count,
        last_attempted_at = CURRENT_TIMESTAMP
    """, (to_user_id, from_user_id))
    cursor.execute("DELETE FROM mistakes_book WHERE user_id = ?", (from_user_id,))

    # 4. Question Progress: merge counts
    cursor.execute("""
    INSERT INTO question_progress (user_id, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at)
    SELECT ?, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at
    FROM question_progress WHERE user_id = ?
    ON CONFLICT(user_id, mcq_id) DO UPDATE SET
        attempt_count = question_progress.attempt_count + excluded.attempt_count,
        correct_count = question_progress.correct_count + excluded.correct_count,
        incorrect_count = question_progress.incorrect_count + excluded.incorrect_count,
        last_attempted_at = CASE
            WHEN question_progress.last_attempted_at IS NULL THEN excluded.last_attempted_at
            WHEN excluded.last_attempted_at IS NULL THEN question_progress.last_attempted_at
            WHEN excluded.last_attempted_at > question_progress.last_attempted_at THEN excluded.last_attempted_at
            ELSE question_progress.last_attempted_at
        END
    """, (to_user_id, from_user_id))
    cursor.execute("DELETE FROM question_progress WHERE user_id = ?", (from_user_id,))

    # 5. Flashcard Progress: insert non-conflicting
    cursor.execute("""
    INSERT OR IGNORE INTO flashcard_progress (user_id, card_key, status, updated_at)
    SELECT ?, card_key, status, updated_at FROM flashcard_progress WHERE user_id = ?
    """, (to_user_id, from_user_id))
    cursor.execute("DELETE FROM flashcard_progress WHERE user_id = ?", (from_user_id,))

    conn.commit()
    conn.close()
    return True


def get_user_sessions(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
    SELECT id, ip_address, user_agent, remember_me, created_at, last_seen_at, expires_at
    FROM sessions
    WHERE user_id = ? AND expires_at > ?
    ORDER BY last_seen_at DESC
    """, (user_id, now_str))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def revoke_session_by_id(user_id, session_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, user_id))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def export_user_data(user_id):
    """Export all user-owned data as a JSON-serializable dict."""
    conn = get_db_connection()
    cursor = conn.cursor()
    profile = get_user_profile(user_id)
    data = {"exported_at": _utcnow().isoformat() + "Z", "profile": profile}
    for tbl in ["attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress", "topic_revisions", "user_preferences"]:
        cursor.execute(f"SELECT * FROM {tbl} WHERE user_id = ?", (user_id,))
        data[tbl] = [dict(r) for r in cursor.fetchall()]
    cursor.execute("SELECT * FROM mcqs WHERE created_by_user_id = ?", (user_id,))
    data["created_mcqs"] = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return data


def delete_user_account(user_id):
    """Hard-delete a user account and all of their personal data (protecting the last owner)."""
    if not user_id or user_id == 'default':
        return False
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
        u_row = cursor.fetchone()
        if not u_row:
            return False
        if (u_row['role'] or 'user').lower() == 'owner':
            cursor.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'owner'")
            cnt_row = cursor.fetchone()
            if int(cnt_row['c'] if isinstance(cnt_row, dict) else cnt_row[0]) <= 1:
                raise ValueError("Cannot delete the last owner")
        for tbl in [
            "sessions", "recovery_codes", "handle_history", "auth_audit_logs", "topic_revisions",
            "user_preferences", "attempts", "bookmarks", "mistakes_book", "question_progress",
            "flashcard_progress", "question_reports", "practice_sessions", "mock_sessions",
            "attempt_events", "question_state", "daily_stats", "notifications", "practice_events",
            "user_notes", "identities",
            "study_targets", "study_checklist", "study_reminders", "study_sessions", "study_revisions", "study_events",
        ]:
            cursor.execute(f"DELETE FROM {tbl} WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM mcqs WHERE created_by_user_id = ?", (user_id,))
        cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def has_unclaimed_legacy_data(user_id):
    """Return True if 'default' has legacy progress and this user hasn't decided yet."""
    if not user_id or user_id == 'default':
        return False
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT legacy_claimed FROM users WHERE user_id = ?", (user_id,))
    u = cursor.fetchone()
    if not u or u['legacy_claimed']:
        conn.close()
        return False
    cursor.execute("SELECT COUNT(*) AS c FROM attempts WHERE user_id = 'default'")
    a_cnt = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) AS c FROM mistakes_book WHERE user_id = 'default'")
    m_cnt = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) AS c FROM question_progress WHERE user_id = 'default'")
    q_cnt = cursor.fetchone()['c']
    conn.close()
    return (a_cnt + m_cnt + q_cnt) > 0


def claim_legacy_data(user_id, claim=True):
    """Assign legacy 'default' progress to user_id, or mark declined/archived."""
    if not user_id or user_id == 'default':
        return False
    conn = get_db_connection()
    cursor = conn.cursor()
    if claim:
        migrate_guest_progress('default', user_id)
        cursor.execute("""
        INSERT OR IGNORE INTO topic_revisions (user_id, topic_id, is_revised, last_revised_at)
        SELECT ?, topic_id, is_revised, last_revised_at FROM topic_revisions WHERE user_id = 'default'
        """, (user_id,))
        cursor.execute("DELETE FROM topic_revisions WHERE user_id = 'default'")
    cursor.execute("UPDATE users SET legacy_claimed = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    return True


def record_step_up(session_id, user_id):
    """Mark the current session and user as freshly step-up authenticated."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE sessions SET last_step_up_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?", (int(session_id), user_id))
        cursor.execute("UPDATE users SET last_step_up_at = CURRENT_TIMESTAMP WHERE user_id = ?", (user_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def is_step_up_fresh(sess, max_age_sec=600):
    """Return True if sess has a step-up timestamp within max_age_sec (default 10 min)."""
    if not sess:
        return False
    ts = sess.get("last_step_up_at")
    if not ts:
        return False
    try:
        dt = ts if isinstance(ts, datetime) else datetime.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S")
        return (_utcnow() - dt).total_seconds() <= max_age_sec
    except Exception:
        return False


def setup_totp_for_user(user_id, account_label):
    """Generate TOTP secret, otpauth URI, and 8 hashed backup codes (not enabled until verified)."""
    from app.domain.totp import generate_totp_secret, build_otpauth_uri
    secret = generate_totp_secret()
    uri = build_otpauth_uri(secret, account_label)
    plain_codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
    hashed_codes = [hashlib.sha256(c.encode("utf-8")).hexdigest() for c in plain_codes]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET totp_secret = ?, totp_enabled = 0, totp_backup_codes_json = ? WHERE user_id = ?",
            (secret, json.dumps(hashed_codes), user_id),
        )
        conn.commit()
        return {"secret": secret, "otpauth_uri": uri, "backup_codes": plain_codes}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def enable_totp_for_user(user_id, code):
    """Verify first TOTP code and enable 2FA for user."""
    from app.domain.totp import verify_totp_code
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT totp_secret FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row or not row["totp_secret"]:
            return False, "TOTP has not been initialized."
        if not verify_totp_code(row["totp_secret"], code):
            return False, "Invalid 6-digit TOTP code."
        cursor.execute("UPDATE users SET totp_enabled = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        return True, "Two-factor authentication enabled."
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def is_totp_enabled_for_user(user_id):
    """Return True if user has active TOTP 2FA enabled."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT totp_enabled FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        return bool(row and row["totp_enabled"])
    finally:
        conn.close()


def verify_totp_or_backup_for_user(user_id, code):
    """Verify a 6-digit TOTP code (single-use per time step) or consume a one-time backup code."""
    from app.domain.totp import verify_totp_code_step
    clean = (code or "").strip().upper()
    if not clean:
        return False
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT totp_secret, totp_enabled, totp_backup_codes_json, totp_last_used_step FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row or not row["totp_enabled"]:
            return True
        if row["totp_secret"]:
            step = verify_totp_code_step(row["totp_secret"], clean)
            if step is not None:
                last_step = row.get("totp_last_used_step") if isinstance(row, dict) else (row["totp_last_used_step"] if "totp_last_used_step" in row.keys() else None)
                if last_step is not None and int(step) <= int(last_step):
                    return False
                cursor.execute("UPDATE users SET totp_last_used_step = ? WHERE user_id = ?", (int(step), user_id))
                conn.commit()
                return True
        hashes = json.loads(row["totp_backup_codes_json"] or "[]")
        code_hash = hashlib.sha256(clean.encode("utf-8")).hexdigest()
        if code_hash in hashes:
            hashes.remove(code_hash)
            cursor.execute("UPDATE users SET totp_backup_codes_json = ? WHERE user_id = ?", (json.dumps(hashes), user_id))
            conn.commit()
            return True
        return False
    finally:
        conn.close()


def set_user_view_mode(user_id, mode):
    """Persist admin/student view preference for admin/owner accounts."""
    clean = "student" if mode == "student" else "admin"
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET preferred_view_mode = ? WHERE user_id = ?", (clean, user_id))
        conn.commit()
        return clean
    finally:
        conn.close()


def list_user_identities(user_id):
    """Return linked sign-in methods for user_id."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, provider, provider_subject, email, email_verified, is_primary, linked_at, last_used_at FROM identities WHERE user_id = ? ORDER BY is_primary DESC, id ASC",
            (user_id,),
        )
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def get_merge_preview(user_id_a, user_id_b):
    """Return activity counts for two accounts before merging."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        def _counts(uid):
            res = {"user_id": uid}
            for tbl in ("attempt_events", "mistakes_book", "user_notes", "attempts"):
                r = cursor.execute(f"SELECT COUNT(*) AS c FROM {tbl} WHERE user_id = ?", (uid,)).fetchone()
                res[tbl] = int(r["c"] if isinstance(r, dict) else r[0])
            return res
        return {"primary": _counts(user_id_a), "secondary": _counts(user_id_b)}
    finally:
        conn.close()


def link_google_identity(user_id, google_sub, email="", email_verified=True, ip=None, ua=None):
    """Link a verified Google account to user_id, or detect conflict for merge."""
    clean_sub = ''.join(c for c in str(google_sub) if c.isalnum() or c in '-_')[:58]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM identities WHERE provider = 'google' AND provider_subject = ?", (clean_sub,))
        ex = cursor.fetchone()
        if ex:
            other_uid = ex["user_id"]
            if other_uid == user_id:
                return {"status": "already_linked"}
            return {"status": "conflict", "other_user_id": other_uid, "preview": get_merge_preview(user_id, other_uid)}

        cursor.execute("""
            INSERT INTO identities (user_id, provider, provider_subject, email, email_verified, is_primary, last_used_at)
            VALUES (?, 'google', ?, ?, ?, 0, CURRENT_TIMESTAMP)
        """, (user_id, clean_sub, email, 1 if email_verified else 0))
        cursor.execute("""
            UPDATE users
            SET google_sub = ?, email = COALESCE(email, ?), email_verified = CASE WHEN ? = 1 THEN 1 ELSE email_verified END,
                auth_type = CASE WHEN password_hash IS NOT NULL THEN 'both' ELSE 'google' END
            WHERE user_id = ?
        """, (clean_sub, email, 1 if email_verified else 0, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log_admin_audit(user_id, user_id, "identity.link", "user", user_id, after={"provider": "google", "email": email}, ip=ip, user_agent=ua)
    return {"status": "linked"}


def set_password_identity(user_id, new_password, ip=None, ua=None):
    """Set or update password for a user (min 8 chars) and ensure password identity row."""
    if not new_password or len(new_password) < 8:
        return False, "Password must be at least 8 characters."
    pw_hash = hash_password(new_password)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE users
            SET password_hash = ?, must_reset_password = 0,
                auth_type = CASE WHEN google_sub IS NOT NULL THEN 'both' ELSE 'guest' END
            WHERE user_id = ?
        """, (pw_hash, user_id))
        cursor.execute("""
            INSERT INTO identities (user_id, provider, provider_subject, is_primary, last_used_at)
            VALUES (?, 'password', ?, 0, CURRENT_TIMESTAMP)
            ON CONFLICT (provider, provider_subject) DO UPDATE SET last_used_at = CURRENT_TIMESTAMP
        """, (user_id, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log_admin_audit(user_id, user_id, "identity.password_set", "user", user_id, ip=ip, user_agent=ua)
    return True, "Password updated."


def unlink_identity(user_id, provider, ip=None, ua=None):
    """Unlink a sign-in method if at least one other sign-in method remains."""
    provider = (provider or "").strip().lower()
    if provider not in ("password", "google"):
        return False, "Invalid provider."
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT provider FROM identities WHERE user_id = ?", (user_id,))
        provs = [r["provider"] for r in cursor.fetchall()]
        if provider not in provs:
            return False, "Sign-in method is not linked."
        if len(provs) <= 1:
            return False, "Cannot unlink your only remaining sign-in method."
        cursor.execute("DELETE FROM identities WHERE user_id = ? AND provider = ?", (user_id, provider))
        if provider == "google":
            cursor.execute("UPDATE users SET google_sub = NULL, auth_type = 'guest' WHERE user_id = ?", (user_id,))
        else:
            cursor.execute("UPDATE users SET password_hash = NULL, auth_type = 'google' WHERE user_id = ?", (user_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log_admin_audit(user_id, user_id, "identity.unlink", "user", user_id, after={"provider": provider}, ip=ip, user_agent=ua)
    return True, "Sign-in method unlinked."


def set_primary_identity(user_id, provider):
    """Set primary sign-in method label for display."""
    provider = (provider or "").strip().lower()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE identities SET is_primary = CASE WHEN provider = ? THEN 1 ELSE 0 END WHERE user_id = ?", (provider, user_id))
        conn.commit()
        return True
    finally:
        conn.close()


def merge_accounts(keep_user_id, merge_user_id, ip=None, ua=None):
    """Merge merge_user_id into keep_user_id (refuses admin/owner/suspended accounts)."""
    if not keep_user_id or not merge_user_id or keep_user_id == merge_user_id:
        return False, "Cannot merge an account into itself."
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT role, COALESCE(is_suspended, 0) AS is_suspended FROM users WHERE user_id = ?", (keep_user_id,))
        k_row = cursor.fetchone()
        if not k_row:
            return False, "Primary account not found."
        if (k_row["role"] or "user").lower() in ("admin", "owner"):
            return False, "Admin and owner accounts cannot be merged."

        cursor.execute("SELECT role, COALESCE(is_suspended, 0) AS is_suspended FROM users WHERE user_id = ?", (merge_user_id,))
        m_row = cursor.fetchone()
        if not m_row:
            return False, "Secondary account not found."
        if (m_row["role"] or "user").lower() in ("admin", "owner"):
            return False, "Admin and owner accounts cannot be merged."
        if int(m_row["is_suspended"] or 0):
            return False, "Cannot merge a suspended account."

        preview = get_merge_preview(keep_user_id, merge_user_id)
        for tbl in ("attempts", "attempt_events", "daily_stats", "practice_sessions", "mock_sessions", "question_reports"):
            if tbl == "daily_stats":
                cursor.execute("DELETE FROM daily_stats WHERE user_id = ? AND stat_date IN (SELECT stat_date FROM daily_stats WHERE user_id = ?)", (merge_user_id, keep_user_id))
            cursor.execute(f"UPDATE {tbl} SET user_id = ? WHERE user_id = ?", (keep_user_id, merge_user_id))

        for tbl, key_col in (("bookmarks", "mcq_id"), ("mistakes_book", "mcq_id"), ("user_notes", "target_id")):
            cursor.execute(f"DELETE FROM {tbl} WHERE user_id = ? AND {key_col} IN (SELECT {key_col} FROM {tbl} WHERE user_id = ?)", (merge_user_id, keep_user_id))
            cursor.execute(f"UPDATE {tbl} SET user_id = ? WHERE user_id = ?", (keep_user_id, merge_user_id))

        cursor.execute("DELETE FROM question_state WHERE user_id = ? AND question_id IN (SELECT question_id FROM question_state WHERE user_id = ?)", (merge_user_id, keep_user_id))
        cursor.execute("UPDATE question_state SET user_id = ? WHERE user_id = ?", (keep_user_id, merge_user_id))
        cursor.execute("UPDATE identities SET user_id = ?, is_primary = 0 WHERE user_id = ?", (keep_user_id, merge_user_id))
        cursor.execute("""
            INSERT INTO account_merges (kept_user_id, merged_user_id, snapshot_json)
            VALUES (?, ?, ?)
        """, (keep_user_id, merge_user_id, json.dumps(preview)))
        for tbl in ("sessions", "recovery_codes", "handle_history", "auth_audit_logs", "user_preferences", "question_progress", "flashcard_progress", "topic_revisions", "notifications", "practice_events"):
            cursor.execute(f"DELETE FROM {tbl} WHERE user_id = ?", (merge_user_id,))
        cursor.execute("DELETE FROM users WHERE user_id = ?", (merge_user_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log_admin_audit(keep_user_id, keep_user_id, "identity.merge", "user", merge_user_id, after={"kept_user_id": keep_user_id}, ip=ip, user_agent=ua)
    return True, "Accounts merged."


def get_user_plan_and_entitlements(user_id):
    """Return the user's subscription plan and feature entitlements."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COALESCE(plan_code, 'free') AS plan_code FROM users WHERE user_id = ?", (user_id,))
        u = cursor.fetchone()
        p_code = u["plan_code"] if u else "free"
        cursor.execute("SELECT code, name, description, price_inr FROM plans WHERE code = ?", (p_code,))
        plan = cursor.fetchone()
        cursor.execute("SELECT feature_key, enabled, limit_value FROM entitlements WHERE plan_code = ?", (p_code,))
        ents = {r["feature_key"]: {"enabled": bool(r["enabled"]), "limit": r["limit_value"]} for r in cursor.fetchall()}
        return {
            "plan": dict(plan) if plan else {"code": "free", "name": "Free Plan", "price_inr": 0},
            "entitlements": ents,
        }
    finally:
        conn.close()


def can_user_access_feature(user_id, feature_key):
    """Server-side entitlement check can(user, feature)."""
    info = get_user_plan_and_entitlements(user_id)
    ent = info["entitlements"].get(feature_key)
    return bool(ent and ent.get("enabled"))


# Sibling repository imports bound post-definition to keep module DAG cycle-free
from app.db.admin_repo import (
    log_admin_audit,
)
