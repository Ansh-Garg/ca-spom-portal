"""
CA Final SPOM Testing Platform - Enhanced Backend Server
Features:
- Strict ICAI Section-wise Weightage Allocation
- Option Shuffling & Randomization for Real Conceptual Rigor
- Offline SPOM Recall & ICAI BoS Provenance Badges
- Question Bookmarking & Sectional Breakdown
"""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
import urllib.parse
import urllib.request
import urllib.error
import os
import re
import sys
import csv
import io
import random
import traceback
import gzip
import hashlib
import threading
import time
import uuid
import signal
from datetime import datetime, timezone

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_SEEDS_DIR = os.path.join(_ROOT_DIR, "scripts", "seeds")
for _p in (_ROOT_DIR, _SEEDS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import database
import config
import seed_data
import seed_intelligence
from app.observability import metrics
from app.domain.permissions import (
    has_permission, permissions_for_role, is_admin_role, can_manage,
    normalize_request_path, is_admin_file_path, extract_client_ip,
)
from app.domain.http_utils import parse_int_param
from app.domain.scoring import compute_cbt_duration_minutes

PORT = config.PORT
GOOGLE_CLIENT_ID = config.GOOGLE_CLIENT_ID
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, "public")
PRIVATE_ADMIN_DIR = os.path.join(BASE_DIR, "private_admin")

_ADMIN_RL_LOCK = threading.Lock()
_ADMIN_RL_BUCKETS = {}


def _check_admin_rate_limit(key, max_requests=120, window_sec=60):
    """Thread-safe sliding-window in-memory rate limiter for admin endpoints."""
    now = time.monotonic()
    with _ADMIN_RL_LOCK:
        bucket = _ADMIN_RL_BUCKETS.get(key) or []
        cutoff = now - window_sec
        bucket = [t for t in bucket if t > cutoff]
        if len(bucket) >= max_requests:
            _ADMIN_RL_BUCKETS[key] = bucket
            return False, max(1, int(window_sec - (now - bucket[0])))
        bucket.append(now)
        _ADMIN_RL_BUCKETS[key] = bucket
        return True, 0


class _TTLCache:
    """Thread-safe in-memory TTL cache with prefix invalidation."""
    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key):
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                return None
            exp, val, etag = entry
            if now >= exp:
                del self._data[key]
                return None
            return val, etag

    def set(self, key, val, ttl_sec=300, etag=None):
        exp = time.monotonic() + ttl_sec
        with self._lock:
            self._data[key] = (exp, val, etag)

    def invalidate_prefix(self, prefix):
        with self._lock:
            keys = [k for k in self._data if k.startswith(prefix)]
            for k in keys:
                del self._data[k]

    def clear(self):
        with self._lock:
            self._data.clear()


_CACHE = _TTLCache()


def _invalidate_user_cache(user_id):
    if user_id:
        _CACHE.invalidate_prefix(f"user:{user_id}:")


def _invalidate_global_cache():
    _CACHE.invalidate_prefix("global:")

class SPOMRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        self._current_user_id = 'default'
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)

    def get_user_id(self):
        """Extract user_id from X-User-ID header or spom_uid cookie with safe validation"""
        # 1. Custom HTTP header: X-User-ID (highest priority, set by frontend apiFetch)
        uid_header = self.headers.get('X-User-ID', '').strip()
        if uid_header:
            cleaned = ''.join(c for c in uid_header if c.isalnum() or c in '-_')[:64]
            if cleaned:
                return cleaned

        # 2. HTTP Cookie: spom_uid
        cookie_header = self.headers.get('Cookie', '')
        if cookie_header:
            cookies = [c.strip() for c in cookie_header.split(';')]
            for c in cookies:
                if c.startswith('spom_uid='):
                    uid_cookie = c.split('=', 1)[1].strip()
                    cleaned = ''.join(ch for ch in uid_cookie if ch.isalnum() or ch in '-_')[:64]
                    if cleaned:
                        return cleaned

        return 'default'

    def send_health_response(self):
        """Dedicated, zero-overhead health check response for Render and uptime monitoring (HTTP 200, plain text: OK)"""
        body = b"OK"
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        parsed_url = urllib.parse.urlparse(self.path)
        if parsed_url.path in ["/health", "/healthz"]:
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', '2')
            self.send_header('Connection', 'close')
            self.end_headers()
            return
        return super().do_HEAD()

    def end_headers(self):
        req_id = getattr(self, '_request_id', None) or uuid.uuid4().hex[:12]
        self._request_id = req_id
        self.send_header('X-Request-ID', req_id)
        if not getattr(self, '_custom_cache_headers', False):
            self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
            self.send_header('Pragma', 'no-cache')
            self.send_header('Expires', '0')
        # Phase 2 Security Headers
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin-allow-popups')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        self.send_header(
            'Content-Security-Policy',
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/client; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://accounts.google.com/gsi/style; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https://*.googleusercontent.com; "
            "connect-src 'self' https://accounts.google.com https://oauth2.googleapis.com; "
            "frame-src https://accounts.google.com/gsi/ https://accounts.google.com/;"
        )
        super().end_headers()

    def get_cookie(self, name):
        cookie_header = self.headers.get('Cookie', '')
        for part in cookie_header.split(';'):
            part = part.strip()
            if part.startswith(f"{name}="):
                return part.split('=', 1)[1].strip()
        return None

    def get_client_ip(self):
        return extract_client_ip(
            self.client_address[0] if self.client_address else '127.0.0.1',
            self.headers.get('X-Forwarded-For', ''),
            trusted_proxy_hops=config.TRUSTED_PROXY_HOPS,
        )

    def set_session_cookies(self, raw_token, csrf_token, remember_me=False):
        max_age = 30 * 86400 if remember_me else 7 * 86400
        secure_flag = "; Secure" if (self.headers.get('X-Forwarded-Proto', '').lower() == 'https') else ""
        self.send_header(
            'Set-Cookie',
            f"{config.SESSION_COOKIE_NAME}={raw_token}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax{secure_flag}"
        )
        self.send_header(
            'Set-Cookie',
            f"{config.CSRF_COOKIE_NAME}={csrf_token}; Path=/; Max-Age={max_age}; SameSite=Lax{secure_flag}"
        )

    def get_authenticated_session(self):
        """Return (session_dict, user_profile) from HttpOnly session cookie in 1 JOIN query."""
        raw_tok = self.get_cookie(config.SESSION_COOKIE_NAME)
        if not raw_tok:
            return None, None
        return database.get_session_and_profile(raw_tok)

    def verify_csrf(self, sess):
        """Verify CSRF token via X-CSRF-Token header or double-submit cookie."""
        if not sess:
            return False
        hdr = (self.headers.get('X-CSRF-Token') or '').strip()
        if hdr and hdr == sess.get("csrf_token"):
            return True
        return False

    def _require_permission(self, perm, sess, profile, sensitive=False):
        """Enforce RBAC permission, admin rate limits, and owner 2FA on sensitive actions."""
        if not sess or not profile:
            self.send_json({"success": False, "error": "Authentication required"}, status_code=401)
            return False
        role = (profile.get("role") or "user").lower()
        if not has_permission(role, perm):
            database.log_admin_audit(
                profile.get("user_id"),
                profile.get("handle") or profile.get("user_id"),
                "admin.access_denied",
                "permission",
                perm,
                reason=f"role={role} path={self.path}",
                ip=self.get_client_ip(),
                user_agent=self.headers.get("User-Agent", ""),
            )
            self.send_json({"success": False, "error": "Admin permission required"}, status_code=403)
            return False
        sk = sess.get("id") or profile.get("user_id")
        ok_rl, retry_s = _check_admin_rate_limit(f"adm:{sk}", max_requests=120, window_sec=60)
        if not ok_rl:
            self.send_json({"success": False, "error": f"Admin rate limit exceeded. Retry in {retry_s}s."}, status_code=429)
            return False
        if sensitive:
            ok_srl, s_retry = _check_admin_rate_limit(f"adm_sens:{sk}", max_requests=10, window_sec=60)
            if not ok_srl:
                self.send_json({"success": False, "error": f"Too many sensitive admin requests. Retry in {s_retry}s."}, status_code=429)
                return False
            if role == "owner" and not database.is_totp_enabled_for_user(profile.get("user_id")):
                self.send_json({
                    "success": False,
                    "error": "Two-factor authentication must be enabled on owner accounts before performing sensitive actions.",
                    "totp_setup_required": True,
                }, status_code=403)
                return False
        return True

    def _require_step_up(self, sess):
        """Require password or fresh Google sign-in within the last 10 minutes."""
        if database.is_step_up_fresh(sess, max_age_sec=600):
            return True
        self.send_json({
            "success": False,
            "error": "Step-up authentication required. Please confirm your password.",
            "step_up_required": True,
        }, status_code=403)
        return False

    def clear_session_cookies_headers(self):
        return [
            f"{config.SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
            f"{config.CSRF_COOKIE_NAME}=; Path=/; Max-Age=0; SameSite=Lax",
            "spom_uid=; Path=/; Max-Age=0; SameSite=Lax",
        ]

    def send_json(self, data, status_code=200, user_id=None, extra_cookies=None, cache_control=None, etag=None):
        response_bytes = json.dumps(data, default=str, ensure_ascii=False).encode('utf-8')
        if etag:
            inm = (self.headers.get('If-None-Match') or '').strip()
            if inm == etag and status_code == 200:
                self._custom_cache_headers = True
                self.send_response(304)
                self.send_header('ETag', etag)
                if cache_control:
                    self.send_header('Cache-Control', cache_control)
                self.end_headers()
                return

        accept_enc = self.headers.get('Accept-Encoding', '')
        use_gzip = ('gzip' in accept_enc) and len(response_bytes) > 512
        if use_gzip:
            response_bytes = gzip.compress(response_bytes, compresslevel=5)

        if cache_control or etag:
            self._custom_cache_headers = True

        st_hdr = metrics.finish_request(status_code, len(response_bytes))
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(response_bytes)))
        if st_hdr:
            self.send_header('Server-Timing', st_hdr)
        if use_gzip:
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Vary', 'Accept-Encoding')
        if cache_control:
            self.send_header('Cache-Control', cache_control)
        if etag:
            self.send_header('ETag', etag)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS, DELETE')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-User-ID, X-CSRF-Token')
        if extra_cookies:
            for c_val in extra_cookies:
                self.send_header('Set-Cookie', c_val)
        self.end_headers()
        self.wfile.write(response_bytes)

    def _serve_private_admin(self, filename):
        """Serve admin UI assets exclusively from PRIVATE_ADMIN_DIR with noindex + no-store."""
        allowed = {"admin.html": "text/html; charset=utf-8", "admin.js": "application/javascript; charset=utf-8", "admin.css": "text/css; charset=utf-8"}
        ctype = allowed.get(filename)
        if not ctype:
            return False
        full_path = os.path.abspath(os.path.join(PRIVATE_ADMIN_DIR, filename))
        if not full_path.startswith(os.path.abspath(PRIVATE_ADMIN_DIR)) or not os.path.isfile(full_path):
            return False
        with open(full_path, "rb") as f:
            raw = f.read()
        self._custom_cache_headers = True
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Robots-Tag', 'noindex, nofollow')
        self.end_headers()
        self.wfile.write(raw)
        return True

    def _serve_static_optimized(self, rel_path, cache_control=None):
        """Serve static files from PUBLIC_DIR with ETag, Cache-Control, and gzip (zero DB hits)."""
        norm = normalize_request_path(rel_path)
        if is_admin_file_path(norm):
            return False
        clean_rel = norm.lstrip("/") or "index.html"
        full_path = os.path.abspath(os.path.join(PUBLIC_DIR, clean_rel))
        if not full_path.startswith(os.path.abspath(PUBLIC_DIR)) or not os.path.isfile(full_path):
            return False
        ext = os.path.splitext(full_path)[1].lower()
        mime_map = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".ico": "image/x-icon",
            ".txt": "text/plain; charset=utf-8",
        }
        ctype = mime_map.get(ext, "application/octet-stream")
        with open(full_path, "rb") as f:
            raw = f.read()
        etag = '"' + hashlib.md5(raw).hexdigest()[:16] + '"'
        inm = (self.headers.get('If-None-Match') or '').strip()
        cc = cache_control or ('no-cache' if ext == '.html' else 'public, max-age=86400')
        self._custom_cache_headers = True
        if inm == etag:
            self.send_response(304)
            self.send_header('ETag', etag)
            self.send_header('Cache-Control', cc)
            self.end_headers()
            return True

        accept_enc = self.headers.get('Accept-Encoding', '')
        use_gzip = ('gzip' in accept_enc) and ext in ('.html', '.css', '.js', '.json', '.svg') and len(raw) > 512
        body = gzip.compress(raw, compresslevel=5) if use_gzip else raw
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('ETag', etag)
        self.send_header('Cache-Control', cc)
        if use_gzip:
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Vary', 'Accept-Encoding')
        self.end_headers()
        self.wfile.write(body)
        return True

    def _read_json_body(self, body_bytes):
        """Parse request JSON safely, returning {} on empty body or None after sending 400 on invalid JSON."""
        if not body_bytes:
            return {}
        try:
            parsed = json.loads(body_bytes.decode('utf-8'))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            self.send_json({"success": False, "error": "Invalid JSON payload"}, status_code=400)
            return None

    def _resolve_subject_from_query(self, query, path, default_set='A', allow_none=False):
        """Resolve (subject_id, legacy_set, subject_dict) from ?subject_id= or deprecated ?set=."""
        subject_id = (query.get('subject_id', [None])[0] or '').strip() or None
        set_param = (query.get('set', [None])[0] or '').strip() or None
        if set_param and not subject_id:
            print(f"[DEPRECATED_SET_PARAM] path={path} set={set_param}")
        if allow_none and not subject_id and not set_param:
            return None, None, None
        return database.resolve_subject_context(subject_id=subject_id, set_param=set_param or default_set)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS, DELETE')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-User-ID, X-CSRF-Token')
        self.end_headers()

    def do_GET(self):
        try:
            return self._do_GET_impl()
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"success": False, "error": "Temporary server error. Please retry."}, status_code=503)
            except Exception:
                pass

    def _do_GET_impl(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        self._request_id = uuid.uuid4().hex[:12]
        metrics.start_request(self._request_id, "GET", path)
        if path.startswith("/api/v1/"):
            if path == "/api/v1/dashboard":
                path = "/api/v1/dashboard"
            else:
                path = "/api/" + path[8:]
        query = urllib.parse.parse_qs(parsed_url.query)

        # 0. Dedicated Lightweight Health Check for Render & Uptime Pingers
        if path in ["/health", "/healthz"]:
            self.send_health_response()
            return

        # 0a. DB connectivity check (hits Neon with one SELECT 1)
        if path == "/api/db/ping":
            try:
                conn = database.get_db_connection()
                conn.cursor().execute("SELECT 1")
                conn.close()
                self.send_json({"success": True, "db": "ok"})
            except Exception as e:
                self.send_json({"success": False, "db": "error", "error": str(e)}, status_code=503)
            return

        # 0a2. OAuth Redirect Fallback for Google Sign-In (Layer 3.5: ad-blockers / Safari ITP)
        if path == "/auth/google/start":
            if not GOOGLE_CLIENT_ID:
                self.send_json({"success": False, "code": "missing_config", "error": "Google Sign-In is not configured."}, status_code=503)
                return
            state = secrets.token_urlsafe(24)
            host = self.headers.get("Host", "localhost:8080")
            proto = "https" if (self.headers.get("X-Forwarded-Proto", "").lower() == "https" or (config.IS_PRODUCTION and not host.startswith(("localhost", "127.0.0.1")))) else "http"
            redirect_uri = f"{proto}://{host}/auth/google/callback"
            auth_url = (
                "https://accounts.google.com/o/oauth2/v2/auth?"
                + urllib.parse.urlencode({
                    "client_id": GOOGLE_CLIENT_ID,
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": "openid email profile",
                    "state": state,
                    "prompt": "select_account",
                })
            )
            sec = "; Secure" if proto == "https" else ""
            self.send_response(302)
            self.send_header("Location", auth_url)
            self.send_header("Set-Cookie", f"pl_oauth_state={state}; Path=/; Max-Age=600; HttpOnly; SameSite=Lax{sec}")
            self.end_headers()
            return

        if path == "/auth/google/callback":
            code_param = query.get("code", [""])[0]
            state_param = query.get("state", [""])[0]
            state_cookie = self.get_cookie("pl_oauth_state") or ""
            if not code_param or not state_param or not secrets.compare_digest(state_param, state_cookie):
                self.send_response(302)
                self.send_header("Location", "/login?auth_error=invalid_state")
                self.end_headers()
                return
            host = self.headers.get("Host", "localhost:8080")
            proto = "https" if (self.headers.get("X-Forwarded-Proto", "").lower() == "https" or (config.IS_PRODUCTION and not host.startswith(("localhost", "127.0.0.1")))) else "http"
            redirect_uri = f"{proto}://{host}/auth/google/callback"
            try:
                tok_req = urllib.request.Request(
                    "https://oauth2.googleapis.com/token",
                    data=urllib.parse.urlencode({
                        "code": code_param,
                        "client_id": GOOGLE_CLIENT_ID,
                        "client_secret": config.GOOGLE_CLIENT_SECRET,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    method="POST",
                )
                with urllib.request.urlopen(tok_req, timeout=10) as resp:
                    tok_data = json.loads(resp.read().decode("utf-8"))
                id_tok = tok_data.get("id_token", "")
                from google.oauth2 import id_token as google_id_token
                from google.auth.transport import requests as google_requests
                token_info = google_id_token.verify_oauth2_token(id_tok, google_requests.Request(), GOOGLE_CLIENT_ID, clock_skew_in_seconds=10)
                if not token_info.get("email_verified") or not token_info.get("sub"):
                    raise ValueError("Unverified Google account")
                prof = database.upsert_google_user(
                    google_sub=token_info["sub"],
                    email=token_info.get("email", ""),
                    name=token_info.get("name") or token_info.get("email", "Google User"),
                    picture=token_info.get("picture", ""),
                    email_verified=True,
                )
                raw_tok, csrf_tok, _ = database.create_session(prof["user_id"], self.get_client_ip(), self.headers.get("User-Agent", ""), remember_me=True)
                sec = "; Secure" if proto == "https" else ""
                self.send_response(302)
                self.send_header("Location", "/choose-id" if prof.get("needs_handle") else "/")
                self.send_header("Set-Cookie", f"{config.SESSION_COOKIE_NAME}={raw_tok}; Path=/; Max-Age={30*86400}; HttpOnly; SameSite=Lax{sec}")
                self.send_header("Set-Cookie", f"{config.CSRF_COOKIE_NAME}={csrf_tok}; Path=/; Max-Age={30*86400}; SameSite=Lax{sec}")
                self.send_header("Set-Cookie", "pl_oauth_state=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")
                self.end_headers()
            except Exception as e:
                print(f"[auth/google/callback] failed code=oauth_callback_error err={e}")
                self.send_response(302)
                self.send_header("Location", "/login?auth_error=google_failed")
                self.end_headers()
            return

        # 0b. Normalized Admin Console gate (assets live in PRIVATE_ADMIN_DIR, unreachable by static handler)
        norm_path = normalize_request_path(path)
        if is_admin_file_path(norm_path):
            sess_adm, prof_adm = self.get_authenticated_session()
            if not sess_adm or not prof_adm or not is_admin_role(prof_adm.get("role")):
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("X-Robots-Tag", "noindex, nofollow")
                self.end_headers()
                self.wfile.write(b"Not found")
                return
            if norm_path in ("/admin", "/admin.html") or norm_path.startswith("/admin/"):
                admin_file = "admin.html"
            elif norm_path == "/admin.js":
                admin_file = "admin.js"
            elif norm_path == "/admin.css":
                admin_file = "admin.css"
            else:
                admin_file = ""
            if admin_file and self._serve_private_admin(admin_file):
                return
            self.send_response(404)
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.end_headers()
            return

        if path in ("/privacy", "/terms", "/disclaimer", "/contact", "/delete-account", "/cookies", "/install", "/sitemap.xml"):
            from app import legal_pages
            rendered = legal_pages.render_legal_or_trust_page(path)
            if not rendered:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"Not found")
                return
            status_code, ctype, raw_bytes = rendered
            self.send_response(status_code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "public, max-age=300")
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.end_headers()
            self.wfile.write(raw_bytes)
            return

        spa_routes = {"/", "/login", "/signup", "/choose-id", "/recover", "/settings", "/app"}
        if not path.startswith("/api/"):
            target = "/index.html" if (path in spa_routes or path.startswith("/profile/") or path.startswith("/settings/")) else path
            if self._serve_static_optimized(target):
                return
            if not os.path.splitext(path)[1]:
                if self._serve_static_optimized("/index.html"):
                    return
            return super().do_GET()

        # 0c. Public Brand & Auth Configuration (no secrets, zero DB hits)
        if path == "/api/config/public":
            sup = config.SUPPORT_EMAIL
            is_placeholder_email = (not sup) or ("[" in sup) or ("yourdomain" in sup.lower())
            self.send_json({
                "success": True,
                "brand_name": config.BRAND_NAME,
                "brand_descriptor": config.BRAND_DESCRIPTOR,
                "support_email": "" if is_placeholder_email else sup,
                "contact_configured": not is_placeholder_email,
                "legal_draft": config.LEGAL_DRAFT,
                "site_url": config.SITE_URL,
                "google_enabled": bool(GOOGLE_CLIENT_ID),
                "google_client_id": GOOGLE_CLIENT_ID,
                "enable_subject_model": config.ENABLE_SUBJECT_MODEL
            }, cache_control="public, max-age=300")
            return

        if path == "/api/auth/config":
            self.send_json({
                "success": True,
                "google_enabled": bool(GOOGLE_CLIENT_ID),
                "google_client_id": GOOGLE_CLIENT_ID
            }, cache_control="public, max-age=300")
            return

        if path == "/api/landing/stats":
            cached = _CACHE.get("global:landing_stats")
            if cached:
                payload, etag = cached
            else:
                stats_data = database.get_landing_stats()
                payload = {"success": True, "data": stats_data}
                etag = '"' + hashlib.md5(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"'
                _CACHE.set("global:landing_stats", payload, ttl_sec=300, etag=etag)
            self.send_json(payload, cache_control="public, max-age=60", etag=etag)
            return

        sess, profile = self.get_authenticated_session()
        user_id = sess["user_id"] if sess else None
        is_admin = bool(profile and is_admin_role(profile.get("role")))
        self._current_user_id = user_id or 'default'

        if path == "/api/handles/check":
            ip = self.get_client_ip()
            allowed, retry_sec = database.check_rate_limit(f"handle_chk:{ip}", max_attempts=40)
            if not allowed:
                self.send_json({"success": False, "error": f"Too many handle checks. Try again in {retry_sec}s."}, status_code=429)
                return
            h = query.get('handle', [''])[0]
            res = database.check_handle_availability(h, exclude_user_id=user_id)
            self.send_json({"success": True, **res})
            return

        if path == "/api/user/me":
            if not sess or not profile:
                self.send_json({"success": True, "authenticated": False, "user_id": None, "profile": None})
                return
            stats = database.get_stats(user_id=user_id)
            role = (profile.get("role") or "user").lower()
            perms = permissions_for_role(role)
            view_mode = "admin" if (is_admin_role(role) and profile.get("preferred_view_mode") != "student") else "student"
            plan_info = database.get_user_plan_and_entitlements(user_id)
            self.send_json({
                "success": True,
                "authenticated": True,
                "user_id": user_id,
                "role": role,
                "permissions": perms,
                "view_mode": view_mode,
                "plan": plan_info["plan"],
                "entitlements": plan_info["entitlements"],
                "profile": profile,
                "csrf_token": sess["csrf_token"],
                "legacy_pending": database.has_unclaimed_legacy_data(user_id),
                "data": stats
            })
            return

        # Auth gate for all remaining /api/* routes
        if path.startswith("/api/"):
            if not sess or not profile:
                self.send_json({"success": False, "error": "Authentication required"}, status_code=401)
                return

        if path == "/api/user/sessions":
            self.send_json({"success": True, "sessions": database.get_user_sessions(user_id)})
            return

        if path == "/api/user/export":
            exported = database.export_user_data(user_id)
            self.send_json({"success": True, "data": exported})
            return

        if path == "/api/user/legacy-status":
            self.send_json({"success": True, "legacy_pending": database.has_unclaimed_legacy_data(user_id)})
            return

        if path == "/api/user/preferences":
            self.send_json({"success": True, "data": database.get_user_preferences(user_id)})
            return

        if path == "/api/subjects":
            self.send_json({
                "success": True,
                "enable_subject_model": config.ENABLE_SUBJECT_MODEL,
                "data": database.get_subjects(user_id=user_id),
            })
            return

        if path.startswith("/api/subjects/") and path.endswith("/chapters"):
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "subjects" and parts[3] == "chapters":
                sid, _, subj = database.resolve_subject_context(subject_id=parts[2])
                chapters = database.get_subject_chapters_with_mastery(sid, user_id=user_id or "default")
                self.send_json({"success": True, "subject_id": sid, "subject": subj, "data": chapters})
                return

        if path == "/api/study-room":
            from app import study_room_repo
            ck_sr = f"user:{user_id}:study_room"
            cached_sr = _CACHE.get(ck_sr)
            if cached_sr:
                snap = cached_sr[0]
            else:
                ch_cached = _CACHE.get("global:sr_chapters")
                db_ch = ch_cached[0] if ch_cached else None
                sb_cached = _CACHE.get("global:sr_subjects")
                db_sb = sb_cached[0] if sb_cached else None
                if db_sb is None:
                    db_sb = database.get_subjects(user_id=None)
                    _CACHE.set("global:sr_subjects", db_sb, ttl_sec=300)
                snap = study_room_repo.get_study_room_snapshot(database, user_id, cached_chapters=db_ch, cached_subjects=db_sb)
                if not ch_cached and snap.get("db_chapters"):
                    _CACHE.set("global:sr_chapters", snap["db_chapters"], ttl_sec=300)
                _CACHE.set(ck_sr, snap, ttl_sec=5)
            self.send_json({"success": True, "data": snap})
            return

        if path in ("/api/dashboard/summary", "/api/v1/dashboard"):
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            ck = f"user:{user_id}:dash_v1:{sid}:{set_name}"
            cached = _CACHE.get(ck)
            if cached:
                summary = cached[0]
            else:
                summary = database.get_v1_dashboard(user_id, set_name=set_name)
                _CACHE.set(ck, summary, ttl_sec=5)
            self.send_json({"success": True, "subject_id": sid, "data": summary})
            return

        if path == "/api/practice/session":
            self.send_json({"success": True, "data": database.get_active_practice_session(user_id)})
            return

        if path == "/api/mock/active":
            conn = database.get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute("SELECT * FROM mock_sessions WHERE user_id = ? AND status = 'active' ORDER BY started_at DESC LIMIT 1", (user_id,))
                row = cur.fetchone()
                data = dict(row) if row else None
                if data and data.get('started_at'):
                    st = data['started_at']
                    st_dt = st if isinstance(st, datetime) else datetime.strptime(str(st)[:19], "%Y-%m-%d %H:%M:%S")
                    elapsed = max(0, int((datetime.now(timezone.utc).replace(tzinfo=None) - st_dt).total_seconds()))
                    data['remaining_seconds'] = max(0, int(data.get('duration_seconds') or 10800) - elapsed)
                self.send_json({"success": True, "data": data})
            finally:
                conn.close()
            return

        if path == "/api/mistakes/analytics":
            self.send_json({"success": True, "data": database.get_mistakes_analytics(user_id)})
            return

        if path == "/api/auth/identities":
            self.send_json({"success": True, "data": database.list_user_identities(user_id)})
            return

        if path == "/api/mcqs/duplicates":
            if not self._require_permission("content.edit", sess, profile):
                return
            self.send_json({"success": True, "data": database.find_duplicate_mcqs()})
            return

        if path == "/api/admin/overview":
            if not self._require_permission("analytics.view", sess, profile):
                return
            self.send_json({"success": True, "data": database.get_admin_overview()})
            return

        if path == "/api/admin/system-health":
            if not self._require_permission("system.view", sess, profile):
                return
            hours = int(query.get('hours', [24])[0] or 24)
            self.send_json({"success": True, "data": metrics.get_system_health(window_hours=hours)})
            return

        if path == "/api/admin/item-analysis":
            if not self._require_permission("analytics.view", sess, profile):
                return
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            self.send_json({"success": True, "subject_id": sid, "data": database.get_admin_item_analysis(set_name=set_name)})
            return

        if path == "/api/admin/audit":
            if not self._require_permission("audit.view", sess, profile):
                return
            rows = database.get_admin_audit_logs(
                actor=query.get('actor', [''])[0],
                action=query.get('action', [''])[0],
                target=query.get('target', [''])[0],
                date_from=query.get('from', [''])[0],
                date_to=query.get('to', [''])[0],
                limit=int(query.get('limit', [100])[0] or 100),
            )
            if query.get('format', [''])[0] == 'csv':
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["id", "created_at", "actor_handle", "action", "target_type", "target_id", "reason", "ip"])
                for r in rows:
                    w.writerow([r["id"], r["created_at"], r["actor_handle"], r["action"], r["target_type"], r["target_id"], r["reason"], r["ip"]])
                raw = buf.getvalue().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="admin_audit_log.csv"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_json({"success": True, "data": rows})
            return

        if path == "/api/admin/users":
            if not self._require_permission("users.view", sess, profile):
                return
            q_str = query.get('q', [''])[0]
            limit, err_l = parse_int_param(query.get('limit', ['50'])[0], 50, 1, 200, "limit")
            offset, err_o = parse_int_param(query.get('offset', ['0'])[0], 0, 0, 100000, "offset")
            if err_l or err_o:
                self.send_json({"success": False, "error": err_l or err_o}, status_code=400)
                return
            role_f = (query.get('role', [''])[0] or '').strip().lower()
            status_f = (query.get('status', [''])[0] or '').strip().lower()
            plan_f = (query.get('plan', [''])[0] or '').strip().lower()
            auth_f = (query.get('auth_type', [''])[0] or '').strip().lower()
            internal_f = (query.get('internal', [''])[0] or '').strip().lower()
            sort_f = (query.get('sort', ['created_desc'])[0] or 'created_desc').strip().lower()
            rows = database.admin_list_users(search=q_str, limit=limit, offset=offset, role=role_f, status=status_f, plan=plan_f, auth_type=auth_f, internal=internal_f, sort=sort_f)
            total = database.admin_count_users(search=q_str, role=role_f, status=status_f, plan=plan_f, auth_type=auth_f, internal=internal_f)
            if query.get('format', [''])[0] == 'csv':
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["user_id", "handle", "display_name", "email", "role", "plan_code", "auth_type", "is_suspended", "totp_enabled", "created_at", "last_login_at", "attempts_count"])
                for r in rows:
                    w.writerow([r.get(k, "") for k in ("user_id", "handle", "display_name", "email", "role", "plan_code", "auth_type", "is_suspended", "totp_enabled", "created_at", "last_login_at", "attempts_count")])
                raw = buf.getvalue().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="admin_users.csv"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_json({"success": True, "data": rows, "total": total, "limit": limit, "offset": offset})
            return

        if path == "/api/admin/security":
            if not self._require_permission("system.view", sess, profile):
                return
            self.send_json({"success": True, "data": database.admin_get_security_overview()})
            return

        if path == "/api/admin/backups":
            if not self._require_permission("system.view", sess, profile):
                return
            self.send_json({"success": True, "data": database.get_backup_status()})
            return

        if path == "/api/admin/user/detail":
            if not self._require_permission("users.view", sess, profile):
                return
            uid_q = (query.get('user_id', [''])[0] or '').strip()
            detail = database.admin_get_user_detail(uid_q) if uid_q else None
            if not detail:
                self.send_json({"success": False, "error": "User not found."}, status_code=404)
                return
            self.send_json({"success": True, "data": detail})
            return

        if path == "/api/recommendations":
            from app import study_room_repo
            from app.domain.icai_schedule import build_schedule_payload
            from app.domain.personalization import get_personalized_subjects, normalize_sr_settings
            prefs = database.get_user_preferences(user_id)
            prefs_obj = prefs.get("prefs") if isinstance(prefs.get("prefs"), dict) else {}
            sr_settings = normalize_sr_settings(prefs_obj)
            ca_info = (build_schedule_payload(prefs).get("ca_final") or {})
            pers = get_personalized_subjects(ca_info.get("group") or "both", sr_settings.get("spom_status"))
            with database.db_conn() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT * FROM study_revisions WHERE user_id = ? AND status = 'scheduled' ORDER BY due_date ASC",
                    (user_id,),
                )
                revs = [dict(r) for r in cur.fetchall()]
                recs = study_room_repo.get_unified_recommendations(
                    cur, user_id, revisions=revs, active_subject_codes=pers["active_codes"]
                )
            self.send_json({"success": True, "data": recs})
            return

        if path == "/api/admin/content/audit":
            if not self._require_permission("content.review", sess, profile):
                return
            from app.domain.content_audit import audit_mcq, summarize_content_audit
            flt = (query.get('filter', [''])[0] or '').strip().lower()
            set_flt = (query.get('set', [''])[0] or '').strip().upper()
            with database.db_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT id, set_name, chapter_code, chapter_id, subject_id, topic, question, option_a, option_b, option_c, option_d, correct_option, explanation, why_incorrect_a, why_incorrect_b, why_incorrect_c, why_incorrect_d, source_tag, source_url_or_ref, section_ref, review_status FROM mcqs ORDER BY id ASC")
                all_rows = [dict(r) for r in cur.fetchall()]
            summary = summarize_content_audit(all_rows)
            items = []
            for r in all_rows:
                if set_flt and str(r.get("set_name") or "").upper() != set_flt:
                    continue
                a = audit_mcq(r)
                if flt == "missing_distractors" and not a["missing_distractors"]:
                    continue
                if flt == "boilerplate" and not a["boilerplate_distractors"]:
                    continue
                if flt == "short_explanation" and "short_explanation" not in a["issues"] and "missing_explanation" not in a["issues"]:
                    continue
                if flt == "missing_source" and a["has_source_ref"]:
                    continue
                if flt == "missing_chapter" and a["has_chapter_map"]:
                    continue
                if flt == "approvable" and not a["can_approve"]:
                    continue
                if flt == "approved" and a["review_status"] != "approved":
                    continue
                items.append({**a, "question": (r.get("question") or "")[:140]})
                if len(items) >= 80:
                    break
            self.send_json({"success": True, "summary": summary, "items": items})
            return

        if path == "/api/admin/mcq":
            if not self._require_permission("content.review", sess, profile):
                return
            mcq_id, err_m = parse_int_param(query.get('id', [None])[0], 0, 1, 10**12, "id")
            if err_m:
                self.send_json({"success": False, "error": err_m}, status_code=400)
                return
            detail = database.admin_get_mcq(mcq_id)
            if not detail:
                self.send_json({"success": False, "error": "MCQ not found."}, status_code=404)
                return
            self.send_json({"success": True, "data": detail})
            return

        if path == "/api/admin/mcqs":
            if not self._require_permission("content.review", sess, profile):
                return
            raw_set = (query.get('set', [''])[0] or query.get('set_name', [''])[0] or '').strip().upper()
            q_str = query.get('q', [''])[0]
            limit, err_l = parse_int_param(query.get('limit', [40])[0], 40, 1, 100, "limit")
            if err_l:
                self.send_json({"success": False, "error": err_l}, status_code=400)
                return
            self.send_json({"success": True, "data": database.admin_search_mcqs(set_name=raw_set, search=q_str, limit=limit)})
            return

        if path == "/api/admin/analytics/funnel":
            if not self._require_permission("analytics.view", sess, profile):
                return
            self.send_json({"success": True, "data": database.admin_get_funnel_analytics()})
            return

        if path == "/api/admin/system/env-check":
            if not self._require_permission("system.view", sess, profile):
                return
            self.send_json({"success": True, "data": database.admin_env_checklist(), "flags": database.get_system_flags()})
            return

        if path == "/api/today":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            exam_day = query.get('exam_day', ['0'])[0] == '1'
            self.send_json({"success": True, "subject_id": sid, "data": database.get_today_plan(user_id, set_name=set_name, exam_day_override=exam_day)})
            return

        if path == "/api/session/next":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            limit = int(query.get('limit', [15])[0] or 15)
            mode = query.get('mode', ['mixed'])[0]
            self.send_json({"success": True, "subject_id": sid, "data": database.get_next_session_queue(user_id, set_name=set_name, limit=limit, mode=mode)})
            return

        if path.startswith("/api/mock/analytics/"):
            try:
                att_id = int(path.split("/")[-1])
            except Exception:
                self.send_json({"success": False, "error": "Invalid attempt ID"}, status_code=400)
                return
            analytics = database.get_mock_analytics(user_id, att_id)
            if not analytics:
                self.send_json({"success": False, "error": "Attempt not found"}, status_code=404)
                return
            self.send_json({"success": True, "data": analytics})
            return

        if path == "/api/review/queue":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            limit = int(query.get('limit', [30])[0] or 30)
            self.send_json({"success": True, "subject_id": sid, "data": database.get_unified_review_queue(user_id, set_name=set_name, limit=limit)})
            return

        if path == "/api/notes":
            q_str = query.get('q', [''])[0]
            t_type = query.get('target_type', [''])[0]
            self.send_json({"success": True, "data": database.get_user_notes(user_id, query=q_str, target_type=t_type)})
            return

        if path == "/api/admin/backup":
            if not self._require_permission("system.manage", sess, profile, sensitive=True):
                return
            if not self._require_step_up(sess):
                return
            from app import backup_service
            include_secrets = query.get("include_secrets", ["0"])[0] == "1"
            passphrase = (self.headers.get("X-Backup-Passphrase") or "").strip()
            try:
                raw, is_enc = backup_service.build_backup_bytes(database, include_secrets=include_secrets, passphrase=passphrase)
            except ValueError as ve:
                self.send_json({"success": False, "error": str(ve)}, status_code=400)
                return
            database.record_backup_metadata(profile.get("handle") or user_id, redacted=not is_enc, size_bytes=len(raw))
            database.log_admin_audit(user_id, profile.get("handle"), "system.backup_download", "system", "db", after={"encrypted": is_enc, "size_bytes": len(raw)}, ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""))
            tag = "encrypted" if is_enc else "redacted"
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Disposition', f'attachment; filename="prepledger_backup_{tag}_{datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")}.json"')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            for i in range(0, len(raw), 65536):
                self.wfile.write(raw[i:i + 65536])
            return

        # 1. Platform Statistics (per-user 45s TTL cache)
        elif path == "/api/stats":
            ck = f"user:{user_id}:stats"
            cached = _CACHE.get(ck)
            if cached:
                stats = cached[0]
            else:
                stats = database.get_stats(user_id=user_id)
                _CACHE.set(ck, stats, ttl_sec=45)
            self.send_json({"success": True, "data": stats, "user_id": user_id})
            return

        # 2. Chapters Metadata (global 5-min TTL cache + ETag)
        elif path == "/api/chapters":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            ck = f"global:chapters:{sid or set_name or 'all'}"
            cached = _CACHE.get(ck)
            if cached:
                payload, etag = cached
            else:
                chapters = database.get_chapters(set_name)
                payload = {"success": True, "subject_id": sid, "data": chapters}
                etag = '"' + hashlib.md5(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"'
                _CACHE.set(ck, payload, ttl_sec=300, etag=etag)
            self.send_json(payload, cache_control="private, max-age=60", etag=etag)
            return

        # 3. Question Bank with Rich Filters
        elif path == "/api/mcqs":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            chapter_code = query.get('chapter', [None])[0]
            source_tag = query.get('source', [None])[0]
            section_group = query.get('section', [None])[0]
            limit = query.get('limit', [None])[0]
            random_order = query.get('random', ['false'])[0].lower() == 'true'
            
            mcqs = database.get_mcqs(
                set_name=set_name, 
                chapter_code=chapter_code, 
                source_tag=source_tag,
                section_group=section_group,
                limit=limit, 
                random_order=random_order,
                user_id=user_id
            )
            self.send_json({"success": True, "count": len(mcqs), "data": mcqs})
            return

        # 4. Bookmarked MCQs (per-user 45s TTL cache)
        elif path == "/api/bookmarks":
            ck = f"user:{user_id}:bookmarks"
            cached = _CACHE.get(ck)
            if cached:
                bookmarks = cached[0]
            else:
                bookmarks = database.get_bookmarked_mcqs(user_id=user_id)
                _CACHE.set(ck, bookmarks, ttl_sec=45)
            self.send_json({"success": True, "count": len(bookmarks), "data": bookmarks, "user_id": user_id})
            return

        # 4b. Question Bank Coverage & Cohort Metrics (per-user 45s TTL cache)
        elif path == "/api/question-bank-coverage":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            ck = f"user:{user_id}:coverage:{sid}:{set_name}"
            cached = _CACHE.get(ck)
            if cached:
                cov = cached[0]
            else:
                cov = database.get_bank_coverage(set_name, user_id=user_id)
                _CACHE.set(ck, cov, ttl_sec=45)
            self.send_json({"success": True, "subject_id": sid, "data": cov, "user_id": user_id})
            return

        # 5. Authentic 100 Marks Mock Generation (Section Weightage + Shuffling)
        elif path == "/api/mock-test":
            sid, set_name, subj = self._resolve_subject_from_query(query, path)
            mode = query.get('mode', ['full_mock_50'])[0] # 'full_mock_50', 'full_mock_70', 'quick_blitz', 'custom_chapters', 'cohort'
            shuffle_options = query.get('shuffle_options', ['true'])[0].lower() == 'true'
            chapters_arg = query.get('chapters', [None])[0] or query.get('chapter', [None])[0]
            cohort_arg = query.get('cohort', [None])[0]

            if cohort_arg:
                # Cohort specific mock test (Never Attempted, Wrong Many Times, Correct Many Times, Attempted)
                pool = database.get_cohort_mcqs(set_name=set_name, cohort=cohort_arg, chapter_codes=chapters_arg, random_order=True, user_id=user_id)
                if not pool:
                    self.send_json({"success": False, "error": f"No questions found in cohort '{cohort_arg}' for Set {set_name}"}, status_code=404)
                    return
                req_count = int(query.get('count', [20])[0])
                if req_count <= 0 or req_count >= len(pool):
                    chosen = list(pool)
                    random.shuffle(chosen)
                else:
                    chosen = random.sample(pool, req_count)

                cohort_label_map = {
                    'never_attempted': 'Never Attempted (Unseen)',
                    'wrong_many_times': 'Wrong Many Times (Needs Practice)',
                    'correct_many_times': 'Correct Many Times (Mastered)',
                    'attempted': 'All Attempted Questions'
                }
                c_lbl = cohort_label_map.get(cohort_arg, cohort_arg.replace('_', ' ').title())
                combined = []
                for q in chosen:
                    q_copy = dict(q)
                    sec_g = q_copy.get('section_group', '')
                    q_copy['section_title'] = sec_g if sec_g else f"Cohort Test · {c_lbl}"
                    combined.append(q_copy)

            elif chapters_arg:
                # Custom single chapter or combination of chapters test
                pool = database.get_mcqs(set_name=set_name, chapter_code=chapters_arg, random_order=True, user_id=user_id)
                if not pool:
                    self.send_json({"success": False, "error": f"No questions found for selected chapters in Set {set_name}"}, status_code=404)
                    return
                req_count = int(query.get('count', [20])[0])
                if req_count <= 0 or req_count >= len(pool):
                    chosen = list(pool)
                    random.shuffle(chosen)
                else:
                    chosen = random.sample(pool, req_count)

                combined = []
                for q in chosen:
                    q_copy = dict(q)
                    sec_g = q_copy.get('section_group', '')
                    q_copy['section_title'] = sec_g if sec_g else f"Chapter Test · {q_copy.get('chapter_code', '')}"
                    combined.append(q_copy)
            else:
                if set_name in ('A', 'B'):
                    if set_name == 'A':
                        part1_group = "Part I"
                        part2_group = "Part II"
                        if mode == 'quick_blitz':
                            target_p1, target_p2 = 17, 8
                        elif mode == 'full_mock_70':
                            target_p1, target_p2 = 49, 21
                        else:
                            target_p1, target_p2 = 35, 15
                    else:
                        part1_group = "Part I"
                        part2_group = "Part II"
                        if mode == 'quick_blitz':
                            target_p1, target_p2 = 13, 12
                        else:
                            target_p1, target_p2 = 25, 25

                    all_p1 = database.get_mcqs(set_name=set_name, section_group=part1_group, random_order=True, user_id=user_id)
                    all_p2 = database.get_mcqs(set_name=set_name, section_group=part2_group, random_order=True, user_id=user_id)

                    if not all_p1 and not all_p2:
                        self.send_json({"success": False, "error": f"No questions found for Set {set_name}"}, status_code=404)
                        return

                    def pick_weighted(pool, count):
                        if not pool:
                            return []
                        chosen = []
                        pool_copy = list(pool)
                        random.shuffle(pool_copy)
                        while len(chosen) < count:
                            for item in pool_copy:
                                if len(chosen) >= count:
                                    break
                                chosen.append(item)
                        return chosen

                    selected_p1 = database.group_case_study_pool(pick_weighted(all_p1, target_p1), all_p1, target_count=target_p1)
                    selected_p2 = database.group_case_study_pool(pick_weighted(all_p2, target_p2), all_p2, target_count=target_p2)

                    combined = []
                    for q in selected_p1:
                        q_copy = dict(q)
                        q_copy['section_title'] = "Part I: Corporate Laws (70 Marks)" if set_name == 'A' else "Part I: Strategic Cost Management (50 Marks)"
                        combined.append(q_copy)

                    for q in selected_p2:
                        q_copy = dict(q)
                        q_copy['section_title'] = "Part II: Economic Laws (30 Marks)" if set_name == 'A' else "Part II: Strategic Performance Management (50 Marks)"
                        combined.append(q_copy)
                else:
                    # CA Final Papers 1-6: draw from subject_id pool
                    pool = database.get_mcqs(set_name=set_name, subject_id=sid, random_order=True, user_id=user_id)
                    if not pool:
                        self.send_json({"success": False, "error": f"No questions found for {set_name}"}, status_code=404)
                        return
                    target_n = 25 if mode == 'quick_blitz' else (70 if mode == 'full_mock_70' else 50)
                    chosen = []
                    pool_copy = list(pool)
                    random.shuffle(pool_copy)
                    while len(chosen) < target_n:
                        for item in pool_copy:
                            if len(chosen) >= target_n:
                                break
                            chosen.append(item)
                    chosen = database.group_case_study_pool(chosen, pool, target_count=target_n)
                    combined = []
                    for q in chosen:
                        q_copy = dict(q)
                        q_copy['section_title'] = q_copy.get('section_group') or subj.get('name', set_name)
                        combined.append(q_copy)

            duration = compute_cbt_duration_minutes(len(combined), mode)
            session_id, final_questions = database.create_server_mock_session(
                user_id=user_id,
                set_name=set_name,
                mode=mode,
                questions=combined,
                shuffle_options=shuffle_options,
                duration_seconds=duration * 60,
            )
            total_marks = sum(q['marks'] for q in final_questions)

            self.send_json({
                "success": True,
                "session_id": session_id,
                "set_name": set_name,
                "mode": mode,
                "total_questions": len(final_questions),
                "total_marks": total_marks,
                "duration_minutes": duration,
                "passing_percentage": 50,
                "passing_marks": total_marks * 0.5,
                "questions": final_questions
            })
            return

        # 6. Test Attempts History
        elif path == "/api/attempts":
            attempts = database.get_attempts(limit=50, user_id=user_id)
            self.send_json({"success": True, "data": attempts, "user_id": user_id})
            return

        # 7. Sample CSV / JSON Templates
        elif path == "/api/template/csv":
            csv_content = (
                "set_name,section_group,chapter_code,topic,question,option_a,option_b,option_c,option_d,correct_option,marks,explanation,section_ref,exam_tip,source_tag,difficulty\n"
                'A,"Part I: Corporate Laws",A_DIR,Independent Directors,"What is the maximum tenure of an Independent Director under Section 149(10)?","3 consecutive years","Up to 5 consecutive years","Up to 2 consecutive terms of up to 5 years each","Indefinite period until removed",C,2,"Section 149(10) allows up to two consecutive terms of up to 5 years each subject to special resolution.","Section 149(10)","Cooling period of 3 years required before re-appointment.","ICAI BoS Module",Moderate\n'
                'B,"Part I: Strategic Cost Management",B_MBE,Target Costing,"What is the fundamental formula of Target Costing?","Target Cost = Cost Plus Desired Margin","Target Cost = Target Selling Price - Desired Profit Margin","Target Cost = Standard Cost - Variances","Target Cost = Marginal Cost + Opportunity Cost",B,2,"Target Costing starts from market driven price and backs out target profit.","Target Costing Concept","Driven by customer willingness to pay and competitive market price.","Offline SPOM Recall",Easy\n'
            )
            csv_bytes = csv_content.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/csv; charset=utf-8')
            self.send_header('Content-Disposition', 'attachment; filename="spom_mcq_upload_template.csv"')
            self.send_header('Content-Length', str(len(csv_bytes)))
            self.end_headers()
            self.wfile.write(csv_bytes)
            return

        elif path == "/api/template/json":
            sample_json = [
                {
                    "set_name": "A",
                    "section_group": "Part I: Corporate Laws",
                    "chapter_code": "A_DIR",
                    "topic": "Independent Director Eligibility",
                    "question": "Can a person who was a Key Managerial Personnel in the holding company 2 years ago be appointed as an Independent Director in the subsidiary?",
                    "option_a": "Yes, cooling period is only 1 year",
                    "option_b": "No, cooling period is 3 financial years under Section 149(6)",
                    "option_c": "Yes, with approval of 90% shareholders",
                    "option_d": "Yes, if Central Government permits",
                    "correct_option": "B",
                    "marks": 2,
                    "explanation": "Section 149(6)(e)(i) bars any person who was a KMP or employee in the company or its holding/subsidiary during any of the 3 immediately preceding financial years.",
                    "section_ref": "Section 149(6)(e)(i)",
                    "exam_tip": "3-year lookback period is strictly applied for KMP and employees!",
                    "source_tag": "ICAI BoS Module",
                    "difficulty": "Moderate"
                }
            ]
            json_bytes = json.dumps(sample_json, indent=2).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Disposition', 'attachment; filename="spom_mcq_upload_template.json"')
            self.send_header('Content-Length', str(len(json_bytes)))
            self.end_headers()
            self.wfile.write(json_bytes)
            return

        # 8. Resources & Study Material Hub
        elif path == "/api/resources":
            resources = {
                "study_materials": [
                    {
                        "set": "A",
                        "title": "ICAI BoS Knowledge Portal - SPOM Set A (Corporate & Economic Laws)",
                        "url": "https://www.icai.org/post/bos-knowledge-portal-spom-set-a",
                        "description": "Complete Modules: Part I Corporate Laws (70 Marks) and Part II Economic Laws (30 Marks), MTPs, Case Digest."
                    },
                    {
                        "set": "B",
                        "title": "ICAI BoS Knowledge Portal - SPOM Set B (Strategic Cost & Performance Management)",
                        "url": "https://www.icai.org/post/bos-knowledge-portal-spom-set-b",
                        "description": "Part I Strategic Cost Management (50 Marks) and Part II Performance Evaluation (50 Marks), Formula Compendium."
                    }
                ],
                "youtube_faculty": [
                    {
                        "name": "CA Harsh Gupta",
                        "subject": "Set A - Law & IBC",
                        "highlights": "Comprehensive Bare Act section marathon, penalty codes, and IBC CIRP timelines."
                    },
                    {
                        "name": "CA Shubham Singhal",
                        "subject": "Set A - Fast Track Summary",
                        "highlights": "Summary charts, tricky MCQ traps breakdown, and FEMA Schedule III limits."
                    },
                    {
                        "name": "CA Sankalp Kanstiya",
                        "subject": "Set B - SCMPE & SCPM",
                        "highlights": "Formula revisions, Throughput Accounting, Transfer Pricing case scenarios, and Fitzgerald & Moon Building Block model."
                    },
                    {
                        "name": "CA Hemant Somani",
                        "subject": "Set A & Set B - SPOM Exam Experience & Hacks",
                        "highlights": "Real TCS iON test center experience, actual question traps, and time management."
                    }
                ],
                "high_yield_traps": [
                    {
                        "set": "A",
                        "topic": "Director Disqualification (Sec 164(2))",
                        "rule": "Vacates office in ALL companies EXCEPT the defaulting company (Proviso to Sec 167(1)(a))."
                    },
                    {
                        "set": "A",
                        "topic": "Woman Director Vacancy (Sec 149(1))",
                        "rule": "Intermittent vacancy to be filled by the Board at the earliest, but not later than immediate next Board Meeting OR 3 months from vacancy date, whichever is LATER."
                    },
                    {
                        "set": "A",
                        "topic": "IBC CIRP Extension & Withdrawal",
                        "rule": "Requires 66% CoC voting share for 90-day extension (outer cap 330 days). Withdrawal under Sec 12A requires 90% voting share."
                    },
                    {
                        "set": "A",
                        "topic": "SEBI LODR Material Related Party Transaction",
                        "rule": "Exceeding Rs 1,000 Crore OR 10% of annual consolidated turnover, WHICHEVER IS LOWER."
                    },
                    {
                        "set": "A",
                        "topic": "FCRA 2010 Crucial Amendments",
                        "rule": "Mandatory account exclusively at SBI New Delhi Main Branch; Administrative expense cap strictly 20% (reduced from 50%)."
                    },
                    {
                        "set": "B",
                        "topic": "Throughput Accounting (Goldratt)",
                        "rule": "Throughput = Sales - Direct Material. Labour and overheads are FIXED factory costs, NOT deducted from Throughput! TA Ratio = Return per bottleneck min / Factory cost per bottleneck min."
                    },
                    {
                        "set": "B",
                        "topic": "Transfer Pricing Golden Rule",
                        "rule": "Min TP = Marginal Cost + Opportunity Cost. If spare capacity -> Opportunity Cost = 0 -> Min TP = Marginal Cost. If full capacity -> Opportunity Cost = Lost Contribution -> Min TP = Market Price."
                    },
                    {
                        "set": "B",
                        "topic": "Fitzgerald & Moon Building Block",
                        "rule": "Standards = Ownership, Achievability, Equity (OAE). Rewards = Clarity, Motivation, Controllability (CMC)."
                    },
                    {
                        "set": "B",
                        "topic": "Economic Value Added (EVA)",
                        "rule": "EVA = NOPAT - (Capital Employed x WACC). Non-cash investments like Brand Building & R&D are capitalized, added back to both NOPAT and Capital Employed."
                    }
                ]
            }
            self.send_json({"success": True, "data": resources})
            return

        # 9. Exam Intelligence Dashboard & Recommendations
        elif path == "/api/intelligence/dashboard":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            stats = database.get_topic_stats(set_name)
            study_today = database.get_study_today_recommendations(set_name, limit=5, user_id=user_id)
            syllabus = database.get_syllabus_versions(set_name)
            self.send_json({
                "success": True,
                "subject_id": sid,
                "set_name": set_name,
                "stats": stats,
                "study_today": study_today,
                "syllabus": syllabus[0] if syllabus else None
            })
            return

        # 10. Exam Intelligence Topics (with explainable 0-100 priority scores)
        elif path == "/api/intelligence/topics":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            chapter_code = query.get('chapter', [None])[0]
            priority_level = query.get('priority', [None])[0]
            search = query.get('search', [None])[0]
            topics = database.get_topics(set_name, chapter_code, priority_level, search)
            self.send_json({"success": True, "subject_id": sid, "count": len(topics), "data": topics})
            return

        # 11. Important Topics & Revision Handbook Content (global 5-min TTL cache + ETag)
        elif path == "/api/handbook":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            chapter_code = query.get('chapter', [None])[0]
            category = query.get('category', [None])[0]
            ck = f"global:handbook:{sid}:{set_name}:{chapter_code or 'all'}:{category or 'all'}"
            cached = _CACHE.get(ck)
            if cached:
                payload, etag = cached
            else:
                content = database.get_handbook_content(set_name, chapter_code, category)
                payload = {"success": True, "subject_id": sid, "count": len(content), "data": content}
                etag = '"' + hashlib.md5(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"'
                _CACHE.set(ck, payload, ttl_sec=300, etag=etag)
            self.send_json(payload, cache_control="private, max-age=60", etag=etag)
            return

        # 11b. Interactive Flashcards Deck (with student mastery state)
        elif path == "/api/flashcards":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            chapter_code = query.get('chapter', [None])[0]
            cards = database.get_flashcards(set_name, chapter_code, user_id=user_id)
            self.send_json({"success": True, "subject_id": sid, "count": len(cards), "data": cards, "user_id": user_id})
            return

        # 11c. Instant Limits, Thresholds & Formulas Search
        elif path == "/api/handbook/search":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            q_text = query.get('q', [''])[0].strip()
            results = database.search_handbook_limits(set_name, q_text)
            self.send_json({"success": True, "subject_id": sid, "count": len(results), "data": results})
            return

        # 11d. Exam Readiness Index & Passing Predictor (per-user 45s TTL cache)
        elif path == "/api/readiness":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            ck = f"user:{user_id}:readiness:{sid}:{set_name}"
            cached = _CACHE.get(ck)
            if cached:
                readiness = cached[0]
            else:
                readiness = database.get_exam_readiness(user_id=user_id, set_name=set_name)
                _CACHE.set(ck, readiness, ttl_sec=45)
            self.send_json({"success": True, "subject_id": sid, "data": readiness, "user_id": user_id})
            return

        # 12. My Mistakes Book (supports optional pagination)
        elif path == "/api/mistakes":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            status = query.get('status', [None])[0]
            limit = query.get('limit', [None])[0]
            offset = int(query.get('offset', [0])[0] or 0)
            mistakes = database.get_mistakes_book(set_name, status, user_id=user_id, limit=limit, offset=offset)
            self.send_json({"success": True, "subject_id": sid, "count": len(mistakes), "data": mistakes, "user_id": user_id})
            return

        # 13. Intelligent Practice Engine (10 Modes + Immediate Feedback)
        elif path == "/api/practice/questions":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            mode = query.get('mode', ['mixed'])[0]
            chapter_code = query.get('chapter', [None])[0] or query.get('chapters', [None])[0]
            count = int(query.get('count', [10])[0])
            cohort = query.get('cohort', [None])[0]
            shuffle_options = query.get('shuffle_options', ['true'])[0].lower() == 'true'

            questions = database.get_practice_questions(set_name, mode, chapter_code, count, cohort=cohort, user_id=user_id)
            drill_sid, final_qs = database.create_server_drill_session(
                user_id=user_id,
                set_name=set_name,
                mode=mode,
                questions=questions,
                shuffle_options=shuffle_options,
            )
            self.send_json({
                "success": True,
                "session_id": drill_sid,
                "subject_id": sid,
                "set_name": set_name,
                "mode": mode,
                "count": len(final_qs),
                "questions": final_qs
            })
            return

        elif path == "/api/practice/reveal":
            sid = query.get('session_id', [None])[0]
            if not sid:
                self.send_json({"success": False, "error": "Missing session_id"}, status_code=400)
                return
            items, err = database.get_server_drill_reveals(user_id=user_id, session_id=int(sid))
            if err:
                msg, code = err
                self.send_json({"success": False, "error": msg}, status_code=code)
                return
            self.send_json({"success": True, "items": items})
            return

        # 14. Research Records & Audit Log
        elif path == "/api/research/logs":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            source_type = query.get('source_type', [None])[0]
            records = database.get_research_records(set_name, source_type)
            self.send_json({"success": True, "subject_id": sid, "count": len(records), "data": records})
            return

        # 15. Syllabus & Amendment Status
        elif path == "/api/syllabus/status":
            sid, set_name, _ = self._resolve_subject_from_query(query, path, allow_none=True)
            versions = database.get_syllabus_versions(set_name)
            self.send_json({"success": True, "subject_id": sid, "data": versions})
            return

        # Serve SPA routes cleanly via public/index.html, or static files
        spa_routes = {"/", "/login", "/signup", "/choose-id", "/recover", "/settings", "/app"}
        if path in spa_routes or path.startswith("/profile/"):
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        try:
            return self._do_POST_impl()
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"success": False, "error": "Temporary server error. Please retry."}, status_code=503)
            except Exception:
                pass

    def _do_POST_impl(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        if path.startswith("/api/v1/"):
            path = "/api/" + path[8:]

        PUBLIC_POST_PATHS = {
            "/api/auth/google", "/api/auth/guest", "/api/auth/guest/signup",
            "/api/auth/login", "/api/auth/recover", "/api/auth/logout"
        }

        sess, profile = self.get_authenticated_session()
        user_id = sess["user_id"] if sess else None
        is_admin = bool(profile and is_admin_role(profile.get("role")))
        self._current_user_id = user_id or 'default'

        if path.startswith("/api/") and path not in PUBLIC_POST_PATHS:
            if not sess or not profile:
                self.send_json({"success": False, "error": "Authentication required"}, status_code=401)
                return
            if not self.verify_csrf(sess):
                self.send_json({"success": False, "error": "Invalid or missing CSRF token"}, status_code=403)
                return
            if profile.get("must_reset_password") and path not in ("/api/auth/set-password", "/api/user/password", "/api/auth/recover", "/api/auth/logout"):
                self.send_json({"success": False, "error": "password_reset_required", "message": "Password reset required before continuing."}, status_code=403)
                return

        content_length = int(self.headers.get('Content-Length', 0))
        if content_length > 2 * 1024 * 1024:
            self.send_json({"success": False, "error": "Payload exceeds 2 MB limit"}, status_code=413)
            return
        body_bytes = self.rfile.read(content_length)
        content_type = self.headers.get('Content-Type', '')

        # 1. Bookmark Toggle Endpoint
        if path in ["/api/bookmark/toggle", "/api/bookmark"]:
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                mcq_id = int(data.get('mcq_id'))
                notes = data.get('notes', '')
                is_bm = database.toggle_bookmark(mcq_id, notes, user_id=user_id)
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "is_bookmarked": is_bm, "mcq_id": mcq_id, "user_id": user_id})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        if path == "/api/notes":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                saved = database.upsert_user_note(
                    user_id,
                    data.get('target_type', 'mcq'),
                    data.get('target_id'),
                    title=data.get('title', ''),
                    body=data.get('body', ''),
                )
                if not saved:
                    self.send_json({"success": False, "error": "target_id is required"}, status_code=400)
                    return
                self.send_json({"success": True, "data": saved})
            except Exception as e:
                self.send_json({"success": False, "error": "Could not save note"}, status_code=400)
            return

        if path == "/api/admin/amendment":
            if not self._require_permission("content.edit", sess, profile):
                return
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                ok = database.flag_amendment(
                    int(data.get('mcq_id')),
                    amendment_date=data.get('amendment_date', ''),
                    amendment_note=data.get('amendment_note', ''),
                    review_status=data.get('review_status'),
                )
                _CACHE.invalidate_prefix("global:")
                self.send_json({"success": ok})
            except Exception:
                self.send_json({"success": False, "error": "Invalid amendment payload"}, status_code=400)
            return

        # 2. Submit Mock Test & Score Calculation
        # 2. Submit Mock Test & Score Calculation (Strictly Evaluated Across ALL Test Questions)
        elif path == "/api/submit-test":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
            except Exception as e:
                self.send_json({"success": False, "error": f"Invalid JSON payload: {str(e)}"}, status_code=400)
                return

            session_id = data.get('session_id')
            if not session_id:
                self.send_json({"success": False, "error": "session_id is required for server-authoritative scoring"}, status_code=400)
                return

            scored, err = database.score_server_mock_session(
                user_id=user_id,
                session_id=session_id,
                responses=data.get('responses', {}),
                time_taken_seconds=int(data.get('time_taken_seconds', 0) or 0),
                tab_switches=int(data.get('tab_switches', 0) or 0),
                confidence_map=data.get('confidence_map'),
                time_map=data.get('time_map'),
            )
            if err:
                self.send_json({"success": False, "error": err}, status_code=400)
                return

            evaluated_items = scored["evaluated_items"]
            set_name = scored["set_name"]
            result_record = {
                "set_name": set_name,
                "mode": scored["mode"],
                "total_questions": scored["total_questions"],
                "attempted": scored["attempted"],
                "unattempted": scored["unattempted"],
                "correct": scored["correct"],
                "incorrect": scored["incorrect"],
                "score": scored["score"],
                "max_marks": scored["max_marks"],
                "percentage": scored["percentage"],
                "passed": scored["passed"],
                "time_taken_seconds": scored["time_taken_seconds"],
                "breakdown": {
                    "part1": {
                        "score": scored["part1_score"],
                        "max_marks": scored["part1_max"],
                        "percentage": round((scored["part1_score"] / scored["part1_max"] * 100) if scored["part1_max"] > 0 else 0, 1),
                    },
                    "part2": {
                        "score": scored["part2_score"],
                        "max_marks": scored["part2_max"],
                        "percentage": round((scored["part2_score"] / scored["part2_max"] * 100) if scored["part2_max"] > 0 else 0, 1),
                    },
                    "chapters": scored["chapter_breakdown"],
                },
                "responses": [
                    {
                        "id": it["id"],
                        "is_attempted": it["is_attempted"],
                        "is_correct": it["is_correct"],
                        "selected_option": it.get("orig_sel_key"),
                        "confidence": it.get("confidence"),
                        "time_taken_sec": it.get("time_taken_sec"),
                    }
                    for it in evaluated_items
                ],
            }

            saved_attempt = database.save_attempt(
                result_record,
                user_id=user_id,
                client_event_id=data.get('client_event_id'),
            )
            _invalidate_user_cache(user_id)

            self.send_json({
                "success": True,
                "attempt_id": saved_attempt['id'],
                "result": {
                    **scored,
                    "sectional_breakdown": result_record["breakdown"],
                    "questions": evaluated_items,
                    "responses": evaluated_items,
                },
            })
            return

        elif path == "/api/practice/check":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                res, err = database.check_server_drill_answer(
                    user_id=user_id,
                    session_id=int(data.get('session_id')),
                    mcq_id=int(data.get('mcq_id')),
                    selected_option_id=data.get('selected_option_id'),
                    confidence=data.get('confidence'),
                    time_spent_sec=int(data.get('time_spent_sec', 0) or 0),
                    client_event_id=data.get('client_event_id'),
                )
                if err:
                    msg, code = err
                    self.send_json({"success": False, "error": msg}, status_code=code)
                    return
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "data": res})
            except Exception:
                self.send_json({"success": False, "error": "Invalid drill check payload"}, status_code=400)
            return

        elif path == "/api/admin/bootstrap":
            ip = self.get_client_ip()
            ok_rl, retry_s = database.check_rate_limit(f"bootstrap_ip:{ip}", max_attempts=5)
            if not ok_rl:
                self.send_json({"success": False, "error": f"Too many bootstrap attempts. Retry in {retry_s}s."}, status_code=429)
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            ok, msg = database.bootstrap_owner(
                user_id=user_id,
                token=data.get('token', ''),
                ip=ip,
                user_agent=self.headers.get('User-Agent', ''),
            )
            database.record_auth_attempt(f"bootstrap_ip:{ip}", "bootstrap", success=ok)
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 403)
            return

        # Record immediate practice drill question attempt (1 atomic transaction + idempotency)
        elif path == "/api/record-practice-attempt":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                q_id = int(data.get('mcq_id'))
                is_correct = bool(data.get('is_correct'))
                selected_text = data.get('selected_text', '')
                client_event_id = data.get('client_event_id')

                res = database.record_practice_attempt_atomic(
                    user_id=user_id,
                    mcq_id=q_id,
                    is_correct=is_correct,
                    selected_text=selected_text,
                    client_event_id=client_event_id,
                    confidence=data.get('confidence'),
                    time_spent_sec=data.get('time_spent_sec', 0),
                )
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "user_id": user_id, **res})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 3. Add Single MCQ
        elif path == "/api/mcq":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
            except Exception as e:
                self.send_json({"success": False, "error": f"Invalid JSON payload: {str(e)}"}, status_code=400)
                return

            required = ['set_name', 'question', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_option']
            missing = [r for r in required if not data.get(r)]
            if missing:
                self.send_json({"success": False, "error": f"Missing required fields: {', '.join(missing)}"}, status_code=400)
                return

            new_id = database.add_mcq(data, user_id=user_id, is_admin=is_admin)
            _invalidate_global_cache()
            self.send_json({"success": True, "message": "MCQ added successfully", "mcq_id": new_id})
            return

        # 4. Delete Single MCQ (Owner or Admin only)
        elif path == "/api/mcq/delete":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                mcq_id = data.get('id')
            except Exception:
                mcq_id = None

            if not mcq_id:
                self.send_json({"success": False, "error": "MCQ id is required"}, status_code=400)
                return

            deleted = database.delete_mcq(int(mcq_id), user_id=user_id, is_admin=is_admin)
            if deleted:
                _invalidate_global_cache()
                self.send_json({"success": True, "message": f"MCQ #{mcq_id} deleted successfully"})
            else:
                self.send_json({"success": False, "error": "MCQ not found or not authorized"}, status_code=403)
            return

        # 5. Bulk Upload (CSV / JSON) — Admin-only
        elif path in ["/api/mcqs/bulk-upload", "/api/upload"]:
            if not self._require_permission("content.edit", sess, profile):
                return
            content_str = body_bytes.decode('utf-8', errors='ignore')
            items_to_insert = []
            
            if "application/json" in content_type or content_str.strip().startswith("[") or content_str.strip().startswith("{"):
                try:
                    parsed = json.loads(content_str)
                    items_to_insert = parsed.get("mcqs", parsed) if isinstance(parsed, dict) else parsed
                except Exception as e:
                    self.send_json({"success": False, "error": f"Failed to parse JSON: {str(e)}"}, status_code=400)
                    return
            else:
                try:
                    f = io.StringIO(content_str)
                    reader = csv.DictReader(f)
                    for row in reader:
                        cleaned_row = {k.strip(): v.strip() for k, v in row.items() if k}
                        if cleaned_row.get('question'):
                            items_to_insert.append(cleaned_row)
                except Exception as e:
                    self.send_json({"success": False, "error": f"Failed to parse CSV: {str(e)}"}, status_code=400)
                    return

            if not items_to_insert:
                self.send_json({"success": False, "error": "No valid MCQs found in payload."}, status_code=400)
                return

            added_count = 0
            errors = []
            for idx, item in enumerate(items_to_insert):
                try:
                    set_name = item.get('set_name', 'A').strip().upper()
                    if set_name not in ['A', 'B']:
                        set_name = 'A'
                    
                    correct_opt = item.get('correct_option', 'A').strip().upper()
                    if correct_opt not in ['A', 'B', 'C', 'D']:
                        correct_opt = 'A'

                    mcq_payload = {
                        "set_name": set_name,
                        "section_group": item.get('section_group', ''),
                        "chapter_code": item.get('chapter_code', f"{set_name}_DIR" if set_name=='A' else f"{set_name}_SCM"),
                        "topic": item.get('topic', 'General'),
                        "question": item.get('question', ''),
                        "option_a": item.get('option_a', ''),
                        "option_b": item.get('option_b', ''),
                        "option_c": item.get('option_c', ''),
                        "option_d": item.get('option_d', ''),
                        "correct_option": correct_opt,
                        "marks": int(item.get('marks', 2)),
                        "explanation": item.get('explanation', ''),
                        "section_ref": item.get('section_ref', ''),
                        "exam_tip": item.get('exam_tip', ''),
                        "source_tag": item.get('source_tag', 'ICAI BoS Module'),
                        "difficulty": item.get('difficulty', 'Moderate'),
                        "is_case_study": 1 if item.get('is_case_study') in [1, True, '1', 'true', 'True'] else 0,
                        "case_scenario": item.get('case_scenario', ''),
                        "is_user_uploaded": True
                    }

                    if mcq_payload['question'] and mcq_payload['option_a'] and mcq_payload['option_b']:
                        database.add_mcq(mcq_payload, user_id=user_id, is_admin=is_admin)
                        added_count += 1
                    else:
                        errors.append(f"Row #{idx + 1}: Missing question or options.")
                except Exception as ex:
                    errors.append(f"Row #{idx + 1}: {str(ex)}")

            if added_count > 0:
                _invalidate_global_cache()
            self.send_json({
                "success": True,
                "message": f"Successfully uploaded {added_count} MCQs into the database.",
                "added_count": added_count,
                "total_rows": len(items_to_insert),
                "errors": errors
            })
            return

        # 6. Mark Topic Revised / Unrevised (Per-User)
        elif path == "/api/intelligence/topic/revise":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                topic_id = int(data.get('topic_id'))
                is_revised = int(data.get('is_revised', 1))
                database.mark_topic_revised(topic_id, is_revised, user_id=user_id)
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "topic_id": topic_id, "is_revised": is_revised})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 7. Update Mistakes Book Status & Notes
        elif path == "/api/mistakes/status":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                mistake_id = int(data.get('mistake_id'))
                status = data.get('status', 'Reviewed')
                notes = data.get('notes', None)
                database.update_mistake_status(mistake_id, status, notes, user_id=user_id)
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "mistake_id": mistake_id, "status": status, "user_id": user_id})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 8. Research Ingestion Record (Admin-only)
        elif path == "/api/research/ingest":
            if not self._require_permission("content.edit", sess, profile):
                return
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                new_id = database.add_research_record(data)
                self.send_json({"success": True, "id": new_id, "message": "Research record ingested successfully."})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 9. Reset User Progress
        elif path == "/api/user/reset":
            try:
                res = database.reset_user_progress(user_id=user_id, allow_default=True)
                self.send_json({"success": True, "user_id": user_id, "message": "User workspace progress reset successfully."})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=500)
            return

        # 10. Flashcard Progress Update (Spaced Repetition Mastery)
        elif path == "/api/flashcards/progress":
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                card_key = data.get('card_key', '')
                status = data.get('status', 'learning')
                if not card_key:
                    self.send_json({"success": False, "error": "card_key is required"}, status_code=400)
                    return
                res = database.update_flashcard_progress(user_id=user_id, card_key=card_key, status=status)
                self.send_json({"success": True, "data": res, "user_id": user_id})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 11. Google Sign-In (google-auth + requests when available, graceful fallback to tokeninfo)
        elif path == "/api/auth/google":
            ip = self.get_client_ip()
            ua = self.headers.get('User-Agent', '')
            allowed, retry_sec = database.check_rate_limit(f"google_ip:{ip}", max_attempts=10)
            if not allowed:
                print(f"[auth/google] failed code=rate_limited ip={ip}")
                self.send_json({"success": False, "code": "rate_limited", "error": f"Too many attempts. Try again in {retry_sec}s."}, status_code=429)
                return
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                credential = (data.get('credential') or '').strip()
                remember_me = bool(data.get('remember_me', True))
                guest_user_id = sess["user_id"] if sess and not sess["user_id"].startswith("g_") else (data.get('guest_user_id') or '').strip()
                merge_guest = bool(data.get('merge_guest', True))

                if not credential:
                    print(f"[auth/google] failed code=missing_credential ip={ip}")
                    self.send_json({"success": False, "code": "missing_credential", "error": "Missing Google credential token."}, status_code=400)
                    return

                token_info = None
                try:
                    try:
                        from google.oauth2 import id_token as google_id_token
                        from google.auth.transport import requests as google_requests
                        token_info = google_id_token.verify_oauth2_token(
                            credential,
                            google_requests.Request(),
                            GOOGLE_CLIENT_ID or None,
                            clock_skew_in_seconds=10,
                        )
                    except ImportError:
                        verify_url = f"https://oauth2.googleapis.com/tokeninfo?id_token={urllib.parse.quote(credential)}"
                        req = urllib.request.Request(verify_url, method='GET')
                        with urllib.request.urlopen(req, timeout=8) as resp:
                            token_info = json.loads(resp.read().decode('utf-8'))
                except urllib.error.HTTPError as e:
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=False)
                    print(f"[auth/google] verify failed code=invalid_token stage=verify exc=HTTPError({e.code}) ip={ip}")
                    self.send_json({"success": False, "code": "invalid_token", "stage": "verify", "reason": f"HTTPError({e.code})", "error": "Google token verification failed or expired."}, status_code=401)
                    return
                except Exception as e:
                    traceback.print_exc()
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=False)
                    msg_low = str(e).lower()
                    err_code = "expired" if "expired" in msg_low else ("audience_mismatch" if "audience" in msg_low else "invalid_token")
                    print(f"[auth/google] verify failed code={err_code} stage=verify exc={type(e).__name__}: {e} ip={ip}")
                    self.send_json({"success": False, "code": err_code, "stage": "verify", "reason": type(e).__name__, "error": "Google sign-in could not be verified. Please retry."}, status_code=401)
                    return

                if token_info.get('iss') not in ('accounts.google.com', 'https://accounts.google.com'):
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=False, max_attempts=10, lock_minutes=5)
                    print(f"[auth/google] failed code=invalid_token stage=claims_iss ip={ip}")
                    self.send_json({"success": False, "code": "invalid_token", "stage": "claims_iss", "error": "Invalid Google token issuer."}, status_code=401)
                    return

                if GOOGLE_CLIENT_ID and token_info.get('aud') != GOOGLE_CLIENT_ID:
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=False, max_attempts=10, lock_minutes=5)
                    print(f"[auth/google] failed code=audience_mismatch stage=claims_aud ip={ip}")
                    self.send_json({"success": False, "code": "audience_mismatch", "stage": "claims_aud", "error": "Google token audience mismatch."}, status_code=401)
                    return

                email_verified = str(token_info.get('email_verified', '')).lower() in ('true', '1')
                if not email_verified:
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=False, max_attempts=10, lock_minutes=5)
                    print(f"[auth/google] failed code=unverified_email stage=claims_email ip={ip}")
                    self.send_json({"success": False, "code": "unverified_email", "stage": "claims_email", "error": "Google email must be verified."}, status_code=401)
                    return

                google_sub = token_info.get('sub')
                if not google_sub:
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=False, max_attempts=10, lock_minutes=5)
                    print(f"[auth/google] failed code=invalid_token stage=claims_sub ip={ip}")
                    self.send_json({"success": False, "code": "invalid_token", "stage": "claims_sub", "error": "Invalid Google ID token."}, status_code=401)
                    return

                try:
                    profile = database.upsert_google_user(
                        google_sub=google_sub,
                        email=token_info.get('email', ''),
                        name=token_info.get('name') or token_info.get('email', 'Google User'),
                        picture=token_info.get('picture', ''),
                        email_verified=True
                    )
                    target_uid = profile['user_id']

                    merged = False
                    if merge_guest and guest_user_id and guest_user_id != target_uid and not guest_user_id.startswith('g_'):
                        merged = database.migrate_guest_progress(guest_user_id, target_uid)

                    raw_tok, csrf_tok, _ = database.create_session(target_uid, ip, ua, remember_me=remember_me)
                    database.record_auth_attempt(f"google_ip:{ip}", "google", success=True)
                    database.log_auth_event(target_uid, "google_login", ip, ua, {"merged_guest": merged})
                except Exception as e:
                    traceback.print_exc()
                    print(f"[auth/google] db_session failed code=server_error stage=db_session exc={type(e).__name__}: {e} ip={ip}")
                    self.send_json({"success": False, "code": "server_error", "stage": "db_session", "reason": type(e).__name__, "error": "Could not complete Google sign-in on server. Please retry."}, status_code=500)
                    return

                host_hdr = self.headers.get('Host', '').split(':')[0].lower()
                is_https = (self.headers.get('X-Forwarded-Proto', '').lower() == 'https') or (config.IS_PRODUCTION and host_hdr not in ('localhost', '127.0.0.1'))
                sec = "; Secure" if is_https else ""
                max_age = 30 * 86400 if remember_me else 7 * 86400
                cookies = [
                    f"{config.SESSION_COOKIE_NAME}={raw_tok}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax{sec}",
                    f"{config.CSRF_COOKIE_NAME}={csrf_tok}; Path=/; Max-Age={max_age}; SameSite=Lax{sec}",
                ]
                self.send_json({
                    "success": True,
                    "user": profile,
                    "user_id": target_uid,
                    "csrf_token": csrf_tok,
                    "needs_handle": bool(profile.get("needs_handle")),
                    "suggested_handle": profile.get("suggested_handle"),
                    "merged": merged
                }, extra_cookies=cookies)
            except Exception as e:
                traceback.print_exc()
                print(f"[auth/google] request parse failed code=server_error exc={type(e).__name__}: {e} ip={ip}")
                self.send_json({"success": False, "code": "server_error", "stage": "parse", "reason": type(e).__name__, "error": "Invalid Google sign-in request."}, status_code=400)
            return

        # 12. Guest Sign-Up (random guest##### ID + strong PBKDF2 password + 8 recovery codes)
        elif path in ["/api/auth/guest/signup", "/api/auth/guest"]:
            ip = self.get_client_ip()
            ua = self.headers.get('User-Agent', '')
            allowed, retry_sec = database.check_rate_limit(f"signup_ip:{ip}", max_attempts=10)
            if not allowed:
                self.send_json({"success": False, "error": f"Too many sign-ups. Try again in {retry_sec}s."}, status_code=429)
                return
            try:
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                if data.get('website') or data.get('hp_field'):
                    self.send_json({"success": False, "error": "Invalid request."}, status_code=400)
                    return

                password = (data.get('password') or '').strip()
                remember_me = bool(data.get('remember_me', True))
                requested_id = ''.join(c for c in (data.get('sync_id') or data.get('handle') or '').strip() if c.isalnum() or c in '._-')[:24]

                if path == "/api/auth/guest/signup":
                    ok_pw, pw_err = database.validate_password_strength(password, requested_id)
                    if not ok_pw:
                        self.send_json({"success": False, "error": pw_err}, status_code=400)
                        return
                elif password and len(password) < 8:
                    self.send_json({"success": False, "error": "Password must be at least 8 characters."}, status_code=400)
                    return

                # The student's real name is their identity and stays linked to their Guest ID / @handle.
                raw_name = data.get('name') if data.get('name') is not None else data.get('display_name')
                guest_name = None
                if path == "/api/auth/guest/signup" or raw_name:
                    guest_name, name_err = database.validate_display_name(raw_name)
                    if name_err:
                        database.record_auth_attempt(f"signup_ip:{ip}", "signup", success=False)
                        self.send_json({"success": False, "error": name_err, "field": "name"}, status_code=400)
                        return

                profile = database.create_guest_account(
                    password=password or None,
                    custom_id=requested_id or None,
                    name=guest_name
                )
                target_uid = profile['user_id']
                recovery_codes = database.generate_recovery_codes(target_uid, count=8) if password else []

                raw_tok, csrf_tok, _ = database.create_session(target_uid, ip, ua, remember_me=remember_me)
                database.log_auth_event(target_uid, "guest_signup", ip, ua)
                sec = "; Secure" if (self.headers.get('X-Forwarded-Proto', '').lower() == 'https') else ""
                max_age = 30 * 86400 if remember_me else 7 * 86400
                cookies = [
                    f"{config.SESSION_COOKIE_NAME}={raw_tok}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax{sec}",
                    f"{config.CSRF_COOKIE_NAME}={csrf_tok}; Path=/; Max-Age={max_age}; SameSite=Lax{sec}",
                ]
                self.send_json({
                    "success": True,
                    "user": profile,
                    "user_id": target_uid,
                    "csrf_token": csrf_tok,
                    "recovery_codes": recovery_codes
                }, extra_cookies=cookies)
            except Exception as e:
                database.record_auth_attempt(f"signup_ip:{ip}", "signup", success=False)
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 13. Login with Guest ID / @Handle + Password (rate-limited, generic error)
        elif path == "/api/auth/login":
            ip = self.get_client_ip()
            ua = self.headers.get('User-Agent', '')
            try:
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                identifier = (data.get('identifier') or '').strip()
                password = (data.get('password') or '').strip()
                remember_me = bool(data.get('remember_me', False))

                ip_ok, ip_retry = database.check_rate_limit(f"login_ip:{ip}", max_attempts=5)
                id_ok, id_retry = database.check_rate_limit(f"login_id:{identifier.lower()}", max_attempts=5)
                if not ip_ok or not id_ok:
                    wait_s = max(ip_retry, id_retry)
                    self.send_json({"success": False, "error": f"Too many failed attempts. Try again in {wait_s}s."}, status_code=429)
                    return

                profile, err = database.login_with_credentials(identifier, password)
                if err == "account_suspended":
                    database.log_auth_event(None, "login_suspended", ip, ua, {"identifier": identifier[:32]})
                    support = config.SUPPORT_EMAIL or "support"
                    self.send_json({
                        "success": False,
                        "error": "account_suspended",
                        "message": f"This account is suspended. Contact {support} for assistance.",
                    }, status_code=403)
                    return
                if err:
                    database.record_auth_attempt(f"login_ip:{ip}", "login", success=False)
                    if identifier:
                        database.record_auth_attempt(f"login_id:{identifier.lower()}", "login", success=False)
                    database.log_auth_event(None, "login_failed", ip, ua, {"identifier": identifier[:32]})
                    self.send_json({"success": False, "error": "Incorrect ID or password"}, status_code=401)
                    return

                target_uid = profile['user_id']
                if database.is_totp_enabled_for_user(target_uid):
                    totp_code = (data.get('totp_code') or '').strip()
                    if not totp_code:
                        self.send_json({
                            "success": False,
                            "totp_required": True,
                            "error": "Two-factor authentication code required.",
                        }, status_code=401)
                        return
                    t_ok_rl, t_retry = database.check_rate_limit(f"totp_uid:{target_uid}", max_attempts=5)
                    if not t_ok_rl:
                        self.send_json({"success": False, "error": f"Too many 2FA attempts. Retry in {t_retry}s."}, status_code=429)
                        return
                    if not database.verify_totp_or_backup_for_user(target_uid, totp_code):
                        database.record_auth_attempt(f"totp_uid:{target_uid}", "totp_login", success=False)
                        database.log_auth_event(target_uid, "login_totp_failed", ip, ua)
                        self.send_json({"success": False, "totp_required": True, "error": "Invalid or already-used 2FA code."}, status_code=401)
                        return
                    database.record_auth_attempt(f"totp_uid:{target_uid}", "totp_login", success=True)

                database.record_auth_attempt(f"login_ip:{ip}", "login", success=True)
                if identifier:
                    database.record_auth_attempt(f"login_id:{identifier.lower()}", "login", success=True)

                raw_tok, csrf_tok, _ = database.create_session(target_uid, ip, ua, remember_me=remember_me)
                database.log_auth_event(target_uid, "login_success", ip, ua)
                sec = "; Secure" if (self.headers.get('X-Forwarded-Proto', '').lower() == 'https') else ""
                max_age = 30 * 86400 if remember_me else 7 * 86400
                cookies = [
                    f"{config.SESSION_COOKIE_NAME}={raw_tok}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax{sec}",
                    f"{config.CSRF_COOKIE_NAME}={csrf_tok}; Path=/; Max-Age={max_age}; SameSite=Lax{sec}",
                ]
                self.send_json({
                    "success": True,
                    "user": profile,
                    "user_id": target_uid,
                    "csrf_token": csrf_tok
                }, extra_cookies=cookies)
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 14. Recover Password via One-Time Recovery Code
        elif path == "/api/auth/recover":
            ip = self.get_client_ip()
            allowed, retry_sec = database.check_rate_limit(f"recover_ip:{ip}", max_attempts=5)
            if not allowed:
                self.send_json({"success": False, "error": f"Too many recovery attempts. Try again in {retry_sec}s."}, status_code=429)
                return
            try:
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                ok, msg = database.recover_password_with_code(
                    data.get('identifier', ''),
                    data.get('recovery_code', ''),
                    data.get('new_password', '')
                )
                if not ok:
                    database.record_auth_attempt(f"recover_ip:{ip}", "recover", success=False)
                    self.send_json({"success": False, "error": msg}, status_code=400)
                    return
                database.record_auth_attempt(f"recover_ip:{ip}", "recover", success=True)
                self.send_json({"success": True, "message": msg})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 15. Logout (revoke server session + clear cookies)
        elif path == "/api/auth/logout":
            raw_tok = self.get_cookie(config.SESSION_COOKIE_NAME)
            if raw_tok:
                database.revoke_session(raw_tok)
            if user_id:
                database.log_auth_event(user_id, "logout", self.get_client_ip(), self.headers.get('User-Agent', ''))
            self.send_json({"success": True, "message": "Logged out."}, extra_cookies=self.clear_session_cookies_headers())
            return

        # 16a. Update display name (the student's real name, linked to their ID / @handle)
        elif path == "/api/user/profile":
            try:
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                raw_name = data.get('display_name') if data.get('display_name') is not None else data.get('name')
                prof, err = database.update_display_name(user_id, raw_name)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                    return
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "user": prof})
            except Exception:
                traceback.print_exc()
                self.send_json({"success": False, "error": "Could not update your name."}, status_code=400)
            return

        # 16. Choose / Change Unique @Handle (atomic + cool-down)
        elif path in ["/api/auth/choose-id", "/api/auth/username"]:
            try:
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                new_handle = (data.get('handle') or data.get('username') or '').strip()
                enforce_cooldown = (path == "/api/auth/username")
                prof, err = database.claim_handle_atomic(user_id, new_handle, enforce_cooldown=enforce_cooldown)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=409 if "taken" in err.lower() else 400)
                    return
                self.send_json({"success": True, "user": prof, "user_id": user_id})
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 17. Set / Update Password + Clear must_reset_password + Rotate Session
        elif path in ("/api/auth/set-password", "/api/user/password"):
            try:
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                password = (data.get('password') or '').strip()
                ok_pw, pw_err = database.validate_password_strength(password, profile.get('handle', ''))
                if not ok_pw:
                    self.send_json({"success": False, "error": pw_err}, status_code=400)
                    return
                updated = database.set_user_password(user_id, password)
                database.revoke_all_sessions(user_id)
                raw_tok, csrf_tok, _ = database.create_session(user_id, self.get_client_ip(), self.headers.get('User-Agent', ''), remember_me=True)
                database.log_auth_event(user_id, "password_changed", self.get_client_ip())
                sec = "; Secure" if (self.headers.get('X-Forwarded-Proto', '').lower() == 'https') else ""
                cookies = [
                    f"{config.SESSION_COOKIE_NAME}={raw_tok}; Path=/; Max-Age={30 * 86400}; HttpOnly; SameSite=Lax{sec}",
                    f"{config.CSRF_COOKIE_NAME}={csrf_tok}; Path=/; Max-Age={30 * 86400}; SameSite=Lax{sec}",
                ]
                self.send_json({"success": True, "user": updated, "csrf_token": csrf_tok}, extra_cookies=cookies)
            except Exception as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        # 18. Regenerate Recovery Codes
        elif path == "/api/auth/recovery-codes/regenerate":
            codes = database.generate_recovery_codes(user_id, count=8)
            database.log_auth_event(user_id, "recovery_codes_regenerated", self.get_client_ip())
            self.send_json({"success": True, "recovery_codes": codes})
            return

        # 19. Active Sessions Management & Account Lifecycle
        elif path == "/api/user/sessions/revoke":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            sid = int(data.get('session_id', 0))
            ok = database.revoke_session_by_id(user_id, sid)
            self.send_json({"success": ok})
            return

        elif path == "/api/user/logout-all":
            database.revoke_all_sessions(user_id)
            database.log_auth_event(user_id, "logout_all", self.get_client_ip())
            self.send_json({"success": True}, extra_cookies=self.clear_session_cookies_headers())
            return

        elif path == "/api/user/claim-legacy":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            claim = bool(data.get('claim', True))
            ok = database.claim_legacy_data(user_id, claim=claim)
            self.send_json({"success": ok, "claimed": claim})
            return

        elif path == "/api/user/delete":
            if not self._require_step_up(sess):
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            confirm_handle = re.sub(r'^@+', '', (data.get('confirm_handle') or '').strip()).lower()
            expected = (profile.get('handle_lower') or profile.get('handle') or user_id).lower()
            if not confirm_handle or confirm_handle != expected:
                self.send_json({"success": False, "error": "Handle confirmation does not match."}, status_code=400)
                return
            try:
                database.delete_user_account(user_id)
            except ValueError as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
                return
            self.send_json({"success": True}, extra_cookies=self.clear_session_cookies_headers())
            return

        elif path == "/api/user/view-mode":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            req_mode = (data.get('view_mode') or 'student').strip().lower()
            if not is_admin_role(profile.get('role')):
                req_mode = 'student'
            saved_mode = database.set_user_view_mode(user_id, req_mode)
            self.send_json({"success": True, "view_mode": saved_mode})
            return

        elif path == "/api/auth/step-up":
            ok_rl, retry_s = database.check_rate_limit(f"stepup:{user_id}", max_attempts=5)
            if not ok_rl:
                self.send_json({"success": False, "error": f"Too many verification attempts. Retry in {retry_s}s."}, status_code=429)
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            totp_needed = database.is_totp_enabled_for_user(user_id)
            totp_code = (data.get('totp_code') or '').strip()
            pw = data.get('password') or ''
            if pw:
                conn = database.get_db_connection()
                try:
                    row = conn.cursor().execute("SELECT password_hash FROM users WHERE user_id = ?", (user_id,)).fetchone()
                finally:
                    conn.close()
                if not row or not database.verify_password(pw, row['password_hash']):
                    database.record_auth_attempt(f"stepup:{user_id}", "stepup", success=False)
                    self.send_json({"success": False, "error": "Incorrect password."}, status_code=401)
                    return
                if totp_needed:
                    if not totp_code:
                        self.send_json({"success": False, "totp_required": True, "error": "Enter your 6-digit 2FA code along with your password."}, status_code=401)
                        return
                    if not database.verify_totp_or_backup_for_user(user_id, totp_code):
                        database.record_auth_attempt(f"stepup:{user_id}", "stepup", success=False)
                        self.send_json({"success": False, "totp_required": True, "error": "Invalid or already-used 2FA code."}, status_code=401)
                        return
                database.record_auth_attempt(f"stepup:{user_id}", "stepup", success=True)
                database.record_step_up(sess['id'], user_id)
                self.send_json({"success": True})
                return
            id_token = data.get('credential') or ''
            if id_token and GOOGLE_CLIENT_ID:
                try:
                    from google.oauth2 import id_token as g_id_token
                    from google.auth.transport import requests as g_requests
                    idinfo = g_id_token.verify_oauth2_token(id_token, g_requests.Request(), GOOGLE_CLIENT_ID)
                    if idinfo.get('sub') == profile.get('google_sub'):
                        if totp_needed and (not totp_code or not database.verify_totp_or_backup_for_user(user_id, totp_code)):
                            database.record_auth_attempt(f"stepup:{user_id}", "stepup", success=False)
                            self.send_json({"success": False, "totp_required": True, "error": "Valid 2FA code required."}, status_code=401)
                            return
                        database.record_auth_attempt(f"stepup:{user_id}", "stepup", success=True)
                        database.record_step_up(sess['id'], user_id)
                        self.send_json({"success": True})
                        return
                except Exception:
                    pass
            database.record_auth_attempt(f"stepup:{user_id}", "stepup", success=False)
            self.send_json({"success": False, "error": "Password or fresh Google verification required."}, status_code=401)
            return

        elif path == "/api/auth/totp/setup":
            if not is_admin_role(profile.get('role')):
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            res = database.setup_totp_for_user(user_id, profile.get('handle') or user_id)
            self.send_json({"success": True, "data": res})
            return

        elif path == "/api/auth/totp/enable":
            if not is_admin_role(profile.get('role')):
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            ok, msg = database.enable_totp_for_user(user_id, data.get('code', ''))
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/auth/totp/verify":
            ok_rl, retry_s = database.check_rate_limit(f"totp_verify:{user_id}", max_attempts=5)
            if not ok_rl:
                self.send_json({"success": False, "error": f"Too many 2FA attempts. Retry in {retry_s}s."}, status_code=429)
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            ok = database.verify_totp_or_backup_for_user(user_id, data.get('code', ''))
            database.record_auth_attempt(f"totp_verify:{user_id}", "totp_verify", success=ok)
            if ok:
                database.record_step_up(sess['id'], user_id)
            self.send_json({"success": ok}, status_code=200 if ok else 401)
            return

        elif path == "/api/auth/identities/link-google":
            if not self._require_step_up(sess):
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            cred = data.get('credential') or ''
            if not cred or not GOOGLE_CLIENT_ID:
                self.send_json({"success": False, "error": "Google token required"}, status_code=400)
                return
            try:
                from google.oauth2 import id_token as g_id_token
                from google.auth.transport import requests as g_requests
                idinfo = g_id_token.verify_oauth2_token(cred, g_requests.Request(), GOOGLE_CLIENT_ID)
                res = database.link_google_identity(
                    user_id, idinfo['sub'], email=idinfo.get('email', ''),
                    email_verified=bool(idinfo.get('email_verified')),
                    ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""),
                )
                self.send_json({"success": True, **res})
            except Exception as e:
                self.send_json({"success": False, "error": "Google token verification failed"}, status_code=400)
            return

        elif path == "/api/auth/identities/set-password":
            if not self._require_step_up(sess):
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            ok, msg = database.set_password_identity(user_id, data.get('password', ''), ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""))
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/auth/identities/unlink":
            if not self._require_step_up(sess):
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            ok, msg = database.unlink_identity(user_id, data.get('provider', ''), ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""))
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/auth/identities/primary":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            database.set_primary_identity(user_id, data.get('provider', ''))
            self.send_json({"success": True})
            return

        elif path in ("/api/auth/identities/merge", "/api/auth/identities/merge-preview"):
            if not self._require_step_up(sess):
                return
            ip = self.get_client_ip()
            ok_ip, r_ip = database.check_rate_limit(f"merge_ip:{ip}", max_attempts=5)
            ok_u, r_u = database.check_rate_limit(f"merge_uid:{user_id}", max_attempts=5)
            if not ok_ip or not ok_u:
                self.send_json({"success": False, "error": f"Too many merge attempts. Retry in {max(r_ip, r_u)}s."}, status_code=429)
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            # Always derive keep_user_id from authenticated session (ignore client value)
            keep_uid = user_id
            merge_uid = (data.get('merge_user_id') or '').strip()
            if not merge_uid or merge_uid == keep_uid:
                self.send_json({"success": False, "error": "A valid secondary account is required."}, status_code=400)
                return
            with database.db_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT user_id, role, COALESCE(is_suspended, 0) AS is_suspended, password_hash, google_sub FROM users WHERE user_id = ?", (merge_uid,))
                m_row = cur.fetchone()
            if not m_row:
                database.record_auth_attempt(f"merge_uid:{user_id}", "merge", success=False)
                self.send_json({"success": False, "error": "Secondary account not found or invalid credentials."}, status_code=403)
                return
            m_d = dict(m_row)
            if (profile.get("role") or "user").lower() in ("admin", "owner") or (m_d.get("role") or "user").lower() in ("admin", "owner"):
                self.send_json({"success": False, "error": "Admin and owner accounts cannot be merged."}, status_code=403)
                return
            if int(m_d.get("is_suspended") or 0):
                self.send_json({"success": False, "error": "Suspended accounts cannot be merged."}, status_code=403)
                return
            # Require proof of ownership of the secondary account in the same request
            verified_secondary = False
            m_pw = data.get("merge_password") or ""
            m_gcred = data.get("merge_google_credential") or ""
            if m_pw and m_d.get("password_hash") and database.verify_password(m_pw, m_d["password_hash"]):
                verified_secondary = True
            elif m_gcred and GOOGLE_CLIENT_ID and m_d.get("google_sub"):
                try:
                    from google.oauth2 import id_token as g_id_token
                    from google.auth.transport import requests as g_requests
                    idinfo = g_id_token.verify_oauth2_token(m_gcred, g_requests.Request(), GOOGLE_CLIENT_ID)
                    if idinfo.get("sub") == m_d["google_sub"]:
                        verified_secondary = True
                except Exception:
                    verified_secondary = False
            if not verified_secondary:
                database.record_auth_attempt(f"merge_ip:{ip}", "merge", success=False)
                database.record_auth_attempt(f"merge_uid:{user_id}", "merge", success=False)
                self.send_json({"success": False, "error": "Proof of ownership (password or verified Google sign-in) is required for the secondary account."}, status_code=403)
                return
            database.record_auth_attempt(f"merge_uid:{user_id}", "merge", success=True)
            if path.endswith("/merge-preview"):
                preview = database.get_merge_preview(keep_uid, merge_uid)
                self.send_json({"success": True, "data": preview})
                return
            ok, msg = database.merge_accounts(
                keep_user_id=keep_uid,
                merge_user_id=merge_uid,
                ip=ip, ua=self.headers.get("User-Agent", ""),
            )
            _invalidate_user_cache(keep_uid)
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/admin/user/role":
            if not self._require_permission("roles.manage", sess, profile, sensitive=True):
                return
            if not self._require_step_up(sess):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            ok, msg = database.set_user_role(
                user_id, profile.get("handle"), data.get("target_user_id"),
                data.get("role"), reason=data.get("reason", ""),
                ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""),
            )
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/admin/user/internal":
            if not self._require_permission("users.manage", sess, profile):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            ok = database.set_user_internal(
                user_id, profile.get("handle"), data.get("target_user_id"),
                bool(data.get("is_internal", True)),
                ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""),
            )
            _invalidate_global_cache()
            self.send_json({"success": ok}, status_code=200 if ok else 403)
            return

        elif path == "/api/admin/user/suspend":
            if not self._require_permission("users.manage", sess, profile, sensitive=True):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            ok, msg = database.admin_suspend_user(
                user_id, profile.get("handle"), data.get("target_user_id"),
                suspend=bool(data.get("suspend", True)), reason=data.get("reason", ""),
                ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""),
            )
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 403)
            return

        elif path == "/api/admin/user/force-logout":
            if not self._require_permission("users.manage", sess, profile):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            cnt, err = database.admin_force_logout(user_id, profile.get("handle"), data.get("target_user_id"), ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""))
            if err:
                self.send_json({"success": False, "error": err}, status_code=403)
            else:
                self.send_json({"success": True, "revoked": cnt})
            return

        elif path == "/api/admin/session/revoke":
            if not self._require_permission("users.manage", sess, profile):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            sid_val, err_s = parse_int_param(data.get("session_id"), 0, 1, 10**12, "session_id")
            if err_s:
                self.send_json({"success": False, "error": err_s}, status_code=400)
                return
            ok, err = database.admin_revoke_session(user_id, profile.get("handle"), sid_val, data.get("target_user_id"), ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""))
            if err:
                self.send_json({"success": False, "error": err}, status_code=403)
            else:
                self.send_json({"success": ok})
            return

        elif path == "/api/admin/user/force-reset":
            if not self._require_permission("users.manage", sess, profile):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            ok, err = database.admin_force_password_reset(user_id, profile.get("handle"), data.get("target_user_id"), ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""))
            if err:
                self.send_json({"success": False, "error": err}, status_code=403)
            else:
                self.send_json({"success": ok})
            return

        elif path == "/api/admin/user/delete":
            if not self._require_permission("users.manage", sess, profile, sensitive=True):
                return
            if not self._require_step_up(sess):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            tgt = data.get("target_user_id")
            with database.db_conn() as conn:
                cur = conn.cursor()
                allowed_del, err_del = database._check_actor_can_manage(cur, user_id, tgt)
            if not allowed_del:
                self.send_json({"success": False, "error": err_del}, status_code=403)
                return
            try:
                ok = database.delete_user_account(tgt)
                if ok:
                    database.log_admin_audit(user_id, profile.get("handle"), "user.delete", "user", tgt, reason=data.get("reason", ""), ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""))
                self.send_json({"success": ok})
            except ValueError as e:
                self.send_json({"success": False, "error": str(e)}, status_code=400)
            return

        elif path == "/api/admin/plan/assign":
            if not self._require_permission("plans.manage", sess, profile):
                return
            if not self._require_step_up(sess):
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            ok, msg = database.set_user_plan(
                user_id, profile.get("handle"), data.get("target_user_id"),
                data.get("plan_code", "free"), reason=data.get("reason", ""),
                ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""),
            )
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/admin/flags":
            if not self._require_permission("system.manage", sess, profile):
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            ok = database.set_system_flag(user_id, profile.get("handle"), data.get("key", ""), data.get("value", ""), ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""))
            self.send_json({"success": ok})
            return

        elif path == "/api/admin/mcq/approve":
            if not self._require_permission("content.review", sess, profile):
                return
            from app.domain.content_audit import audit_mcq
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            mcq_id = int(data.get('mcq_id', 0))
            approve = bool(data.get('approve', True))
            reject_reason = (data.get('reject_reason') or '').strip()
            if approve:
                with database.db_conn() as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT * FROM mcqs WHERE id = ?", (mcq_id,))
                    mcq_row = cur.fetchone()
                if not mcq_row:
                    self.send_json({"success": False, "error": "MCQ not found."}, status_code=404)
                    return
                chk = audit_mcq(dict(mcq_row))
                if not chk["can_approve"]:
                    self.send_json({
                        "success": False,
                        "error": "Question cannot be approved until all review gates pass.",
                        "issues": chk["issues"],
                        "missing_distractors": chk["missing_distractors"],
                    }, status_code=400)
                    return
            ok = database.approve_pending_mcq(mcq_id, approve=approve, reject_reason=reject_reason)
            if ok:
                _invalidate_global_cache()
                database.log_admin_audit(user_id, profile.get("handle"), "content.mcq_moderate", "mcq", mcq_id, after={"approve": approve}, reason=reject_reason, ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""))
            self.send_json({"success": ok})
            return

        elif path == "/api/admin/mcq/update":
            if not self._require_permission("content.review", sess, profile, sensitive=True):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            mcq_id, err_m = parse_int_param(data.get('id') or data.get('mcq_id'), 0, 1, 10**12, "mcq_id")
            if err_m:
                self.send_json({"success": False, "error": err_m}, status_code=400)
                return
            if "correct_option" in data and data.get("correct_option"):
                with database.db_conn() as conn:
                    row_old = conn.cursor().execute("SELECT correct_option FROM mcqs WHERE id = ?", (mcq_id,)).fetchone()
                if row_old and str(data["correct_option"]).strip().upper() != str(dict(row_old)["correct_option"] or "").upper():
                    if not self._require_step_up(sess):
                        return
            ok, msg = database.admin_update_mcq(
                user_id, profile.get("handle"), mcq_id, data,
                ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""),
            )
            if ok:
                _invalidate_global_cache()
            self.send_json({"success": ok, "message": msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/admin/mcq/delete":
            if not self._require_permission("content.review", sess, profile, sensitive=True):
                return
            if not self._require_step_up(sess):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            mcq_id, err_m = parse_int_param(data.get('id') or data.get('mcq_id'), 0, 1, 10**12, "mcq_id")
            if err_m:
                self.send_json({"success": False, "error": err_m}, status_code=400)
                return
            ok, msg = database.admin_delete_mcq(
                user_id, profile.get("handle"), mcq_id,
                reason=data.get("reason", ""),
                ip=self.get_client_ip(), ua=self.headers.get("User-Agent", ""),
            )
            if ok:
                _invalidate_global_cache()
                _CACHE.invalidate_prefix("user:")
            self.send_json({"success": ok, "message": msg, "error": None if ok else msg}, status_code=200 if ok else 400)
            return

        elif path == "/api/admin/subject/publish":
            if not self._require_permission("content.edit", sess, profile):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            sid = int(data.get('subject_id', 0))
            pub = bool(data.get('is_published', True))
            ok = database.set_subject_published(sid, pub)
            if ok:
                _invalidate_global_cache()
                _CACHE.invalidate_prefix("user:")
                database.log_admin_audit(user_id, profile.get("handle"), "subject.publish", "subject", sid, after={"is_published": pub}, ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""))
            self.send_json({"success": ok, "data": database.get_subjects(user_id=user_id)})
            return

        elif path == "/api/admin/report/resolve":
            if not self._require_permission("reports.resolve", sess, profile):
                return
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            corr_opt = (data.get('corrected_option') or '').strip().upper() or None
            rep_id = int(data.get('report_id', 0))
            ok = database.resolve_question_report(
                rep_id,
                status=data.get('status', 'resolved'),
                admin_notes=data.get('admin_notes', ''),
                corrected_option=corr_opt
            )
            if ok:
                _CACHE.invalidate_prefix("user:")
                database.log_admin_audit(user_id, profile.get("handle"), "report.resolve", "report", rep_id, after={"status": data.get('status', 'resolved'), "corrected_option": corr_opt}, reason=data.get('admin_notes', ''), ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""))
            if ok and corr_opt:
                _invalidate_global_cache()
            self.send_json({"success": ok})
            return

        elif path.startswith("/api/study-room/"):
            from app import study_room_repo
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            sub = path[len("/api/study-room/"):]
            want_snap = self.headers.get("X-Return-Snapshot") == "1"

            def _sr_ok(payload_dict):
                _invalidate_user_cache(user_id)
                if want_snap:
                    ch_cached = _CACHE.get("global:sr_chapters")
                    db_ch = ch_cached[0] if ch_cached else None
                    sb_cached = _CACHE.get("global:sr_subjects")
                    db_sb = sb_cached[0] if sb_cached else None
                    if db_sb is None:
                        db_sb = database.get_subjects(user_id=None)
                        _CACHE.set("global:sr_subjects", db_sb, ttl_sec=300)
                    snap = study_room_repo.get_study_room_snapshot(database, user_id, cached_chapters=db_ch, cached_subjects=db_sb)
                    if not ch_cached and snap.get("db_chapters"):
                        _CACHE.set("global:sr_chapters", snap["db_chapters"], ttl_sec=300)
                    _CACHE.set(f"user:{user_id}:study_room", snap, ttl_sec=5)
                    payload_dict["snapshot"] = snap
                self.send_json(payload_dict)
            if sub == "targets":
                item, err = study_room_repo.upsert_target(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "targets/toggle":
                item, err = study_room_repo.toggle_target(database, user_id, int(data.get("id", 0)))
                if err:
                    self.send_json({"success": False, "error": err}, status_code=404)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "targets/delete":
                ok = study_room_repo.delete_target(database, user_id, int(data.get("id", 0)))
                _sr_ok({"success": ok})
                return
            elif sub == "checklist":
                if data.get("action") == "import_chapters":
                    cnt = study_room_repo.import_subject_chapters_to_checklist(database, user_id, data.get("subject_code", "FR"))
                    _sr_ok({"success": True, "imported": cnt})
                    return
                if data.get("action") == "bulk_add":
                    lines = data.get("lines") or []
                    if isinstance(lines, str):
                        lines = [ln.strip() for ln in lines.splitlines() if ln.strip()]
                    cnt = study_room_repo.bulk_add_checklist_items(database, user_id, data.get("subject_code", "FR"), lines)
                    _sr_ok({"success": True, "imported": cnt})
                    return
                item, err = study_room_repo.upsert_checklist_item(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "checklist/delete":
                ok = study_room_repo.delete_checklist_item(database, user_id, int(data.get("id", 0)))
                _sr_ok({"success": ok})
                return
            elif sub == "reminders":
                item, err = study_room_repo.upsert_reminder(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "reminders/delete":
                ok = study_room_repo.delete_reminder(database, user_id, int(data.get("id", 0)))
                _sr_ok({"success": ok})
                return
            elif sub == "sessions":
                item, err = study_room_repo.log_pomodoro_session(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "revisions":
                item, err = study_room_repo.upsert_revision_item(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "revisions/delete":
                ok = study_room_repo.delete_revision_item(database, user_id, int(data.get("id", 0)))
                _sr_ok({"success": ok})
                return
            elif sub == "mission":
                item, err = study_room_repo.save_mission_update(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "events":
                item, err, code = study_room_repo.upsert_calendar_event(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=code)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "events/move":
                item, err, code = study_room_repo.move_calendar_event(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=code)
                else:
                    _sr_ok({"success": True, "data": item})
                return
            elif sub == "events/delete":
                ok = study_room_repo.delete_calendar_event(database, user_id, int(data.get("id", 0)))
                _sr_ok({"success": ok})
                return
            elif sub == "settings":
                updated, err = study_room_repo.save_study_room_settings(database, user_id, data)
                if err:
                    self.send_json({"success": False, "error": err}, status_code=400)
                else:
                    _sr_ok({"success": True, "data": updated})
                return
            elif sub == "exam-date":
                from app.domain.icai_schedule import (
                    SPOM_CODES,
                    normalize_ca_final_group,
                    validate_ca_final_attempt,
                    validate_spom_date,
                )
                mode = str(data.get("mode") or "").strip().lower()
                patch = {}
                try:
                    if mode == "spom" or data.get("spom_set") or isinstance(data.get("spom_dates"), dict):
                        spom_updates = {}
                        if isinstance(data.get("spom_dates"), dict):
                            for code in SPOM_CODES:
                                if code in data["spom_dates"]:
                                    d_ok, d_err = validate_spom_date(data["spom_dates"].get(code))
                                    if d_err:
                                        self.send_json({"success": False, "error": d_err}, status_code=400)
                                        return
                                    spom_updates[code] = d_ok
                        else:
                            code = str(data.get("spom_set") or "").strip().upper()
                            if code not in SPOM_CODES:
                                self.send_json({"success": False, "error": "Choose LAW_SPOM (Set A) or SCPM_SPOM (Set B)."}, status_code=400)
                                return
                            d_ok, d_err = validate_spom_date(data.get("exam_date") or data.get("booked_date") or "")
                            if d_err:
                                self.send_json({"success": False, "error": d_err}, status_code=400)
                                return
                            spom_updates[code] = d_ok
                        patch["spom_dates"] = spom_updates
                    elif mode == "ca_final" or "ca_final_attempt" in data or "ca_final_group" in data:
                        raw_att = data.get("ca_final_attempt") if "ca_final_attempt" in data else data.get("target_attempt", "")
                        att_ok, att_err = validate_ca_final_attempt(raw_att)
                        if att_err:
                            self.send_json({"success": False, "error": att_err}, status_code=400)
                            return
                        patch["ca_final_attempt"] = att_ok
                        patch["ca_final_group"] = normalize_ca_final_group(data.get("ca_final_group") or "both")
                        patch["sync_attempt_date"] = True
                    else:
                        raw_date = str(data.get("exam_date") or "").strip()[:10]
                        if raw_date:
                            try:
                                datetime.strptime(raw_date, "%Y-%m-%d")
                            except ValueError:
                                self.send_json({"success": False, "error": "Exam date must be YYYY-MM-DD."}, status_code=400)
                                return
                        patch = {
                            "exam_date": raw_date,
                            "target_attempt": str(data.get("target_attempt") or "").strip()[:32],
                        }
                    prefs = database.save_user_preferences(user_id, patch)
                except ValueError as ve:
                    self.send_json({"success": False, "error": str(ve)}, status_code=400)
                    return
                _invalidate_user_cache(user_id)
                self.send_json({"success": True, "data": prefs})
                return
            self.send_json({"success": False, "error": "Unknown study-room action"}, status_code=404)
            return

        elif path == "/api/user/preferences":
            data = self._read_json_body(body_bytes)
            if data is None:
                return
            try:
                prefs = database.save_user_preferences(user_id, data)
            except ValueError as ve:
                self.send_json({"success": False, "error": str(ve)}, status_code=400)
                return
            _invalidate_user_cache(user_id)
            self.send_json({"success": True, "data": prefs})
            return

        elif path.startswith("/api/subjects/") and (path.endswith("/enroll") or path.endswith("/unsubscribe")):
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "subjects":
                data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
                enroll_flag = parts[3] == "enroll"
                notify_flag = bool(data.get("notify_on_launch", False))
                ok, msg = database.enroll_user_subject(user_id, parts[2], enroll=enroll_flag, notify_on_launch=notify_flag)
                _invalidate_user_cache(user_id)
                self.send_json({
                    "success": ok,
                    "message": msg,
                    "data": database.get_subjects(user_id=user_id),
                }, status_code=200 if ok else 400)
                return

        elif path == "/api/practice/report":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            mcq_id = int(data.get('mcq_id', 0))
            if not mcq_id:
                self.send_json({"success": False, "error": "mcq_id required"}, status_code=400)
                return
            rid = database.create_question_report(user_id, mcq_id, data.get('reason', 'wrong_key'), data.get('details', ''))
            self.send_json({"success": True, "report_id": rid})
            return

        elif path == "/api/practice/session":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            sid = database.save_practice_session_state(
                user_id=user_id,
                set_name=data.get('set_name', 'A'),
                mode=data.get('mode', 'mixed'),
                question_ids=data.get('question_ids', []),
                responses=data.get('responses', {}),
                current_index=data.get('current_index', 0),
                elapsed_seconds=data.get('elapsed_seconds', 0),
                status=data.get('status', 'active')
            )
            _invalidate_user_cache(user_id)
            self.send_json({"success": True, "session_id": sid})
            return

        elif path == "/api/mock/start":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            ms = database.start_or_sync_mock_session(
                user_id=user_id,
                set_name=data.get('set_name', 'A'),
                mode=data.get('mode', 'full_mock_50'),
                question_ids=data.get('question_ids', []),
                responses={},
                statuses=data.get('statuses', []),
                current_index=0,
                duration_seconds=int(data.get('duration_seconds', 10800)),
                tab_switches=0,
                status='active'
            )
            self.send_json({"success": True, "data": ms})
            return

        elif path == "/api/mock/sync":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            sid = data.get('session_id')
            if not sid:
                self.send_json({"success": False, "error": "session_id required"}, status_code=400)
                return
            ms = database.start_or_sync_mock_session(
                user_id=user_id,
                set_name=data.get('set_name', 'A'),
                mode=data.get('mode', 'full_mock_50'),
                responses=data.get('responses', {}),
                statuses=data.get('statuses', []),
                current_index=data.get('current_index', 0),
                tab_switches=data.get('tab_switches', 0),
                status=data.get('status', 'active'),
                session_id=sid
            )
            self.send_json({"success": True, "data": ms})
            return

        elif path == "/api/mistakes/bulk-status":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            cnt = database.bulk_update_mistakes(
                user_id=user_id,
                mistake_ids=data.get('ids', []),
                status=data.get('status'),
                archived=data.get('archived'),
                reason_tag=data.get('reason_tag')
            )
            _invalidate_user_cache(user_id)
            self.send_json({"success": True, "updated": cnt})
            return

        elif path == "/api/admin/cache/clear":
            if not self._require_permission("system.manage", sess, profile):
                return
            _CACHE.clear()
            database.log_admin_audit(user_id, profile.get("handle"), "system.cache_clear", "system", "cache", ip=self.get_client_ip(), user_agent=self.headers.get("User-Agent", ""))
            self.send_json({"success": True, "message": "Server cache cleared"})
            return

        self.send_json({"success": False, "error": f"Endpoint not found: {path}"}, status_code=404)

    def do_DELETE(self):
        try:
            return self._do_DELETE_impl()
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"success": False, "error": "Temporary server error. Please retry."}, status_code=503)
            except Exception:
                pass

    def _do_DELETE_impl(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        if path.startswith("/api/v1/"):
            path = "/api/" + path[8:]
        query = urllib.parse.parse_qs(parsed_url.query)

        sess, profile = self.get_authenticated_session()
        if not sess or not profile:
            self.send_json({"success": False, "error": "Authentication required"}, status_code=401)
            return
        if not self.verify_csrf(sess):
            self.send_json({"success": False, "error": "Invalid or missing CSRF token"}, status_code=403)
            return

        user_id = sess["user_id"]
        is_admin = bool(is_admin_role(profile.get("role")))

        if path.startswith("/api/study-room/"):
            from app import study_room_repo
            parts = path.strip("/").split("/")
            # Support DELETE /api/study-room/{resource}/{id}
            if len(parts) == 4 and parts[3].isdigit():
                res_name, item_id = parts[2], int(parts[3])
                deleters = {
                    "targets": study_room_repo.delete_target,
                    "checklist": study_room_repo.delete_checklist_item,
                    "reminders": study_room_repo.delete_reminder,
                    "revisions": study_room_repo.delete_revision_item,
                    "events": study_room_repo.delete_calendar_event,
                }
                fn = deleters.get(res_name)
                if fn:
                    ok = fn(database, user_id, item_id)
                    _invalidate_user_cache(user_id)
                    self.send_json({"success": ok})
                    return

        if path == "/api/notes":
            note_id = query.get('id', [None])[0]
            if not note_id:
                self.send_json({"success": False, "error": "id is required"}, status_code=400)
                return
            ok = database.delete_user_note(user_id, int(note_id))
            self.send_json({"success": ok})
            return

        if path in ["/api/mcq", "/api/mcq/delete"]:
            mcq_id = query.get('id', [None])[0]
            if not mcq_id:
                content_length = int(self.headers.get('Content-Length', 0))
                if content_length > 0:
                    try:
                        body_data = json.loads(self.rfile.read(content_length).decode('utf-8'))
                        mcq_id = body_data.get('id')
                    except Exception:
                        pass
            if mcq_id:
                deleted = database.delete_mcq(int(mcq_id), user_id=user_id, is_admin=is_admin)
                if deleted:
                    _invalidate_global_cache()
                    self.send_json({"success": True, "message": f"MCQ #{mcq_id} deleted successfully"})
                    return
                else:
                    self.send_json({"success": False, "error": "MCQ not found or not authorized"}, status_code=403)
                    return
            self.send_json({"success": False, "error": "MCQ id is required"}, status_code=400)
            return

        self.send_json({"success": False, "error": f"Endpoint not found: {path}"}, status_code=404)

def run_server(port=PORT):
    import threading
    if os.environ.get("RENDER", "").lower() == "true" and not GOOGLE_CLIENT_ID:
        raise RuntimeError("GOOGLE_CLIENT_ID must be set in production (RENDER=true)")

    database.init_db()

    # Seed in a background thread so the HTTP server starts immediately.
    # On Neon, seed operations can take 5-15 s on cold start; we don't want
    # the render health-check to time out waiting for them.
    def _seed_and_warm():
        try:
            seed_data.seed_database()
        except Exception as e:
            print(f"[seed_data] warning: {e}")
        try:
            manifest_path = os.path.join(BASE_DIR, "data", "manifest.json")
            if os.path.exists(manifest_path):
                exp_mcqs = int(json.load(open(manifest_path, "r", encoding="utf-8")).get("counts", {}).get("mcqs", 0))
                with database.db_conn() as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT COUNT(*) AS c FROM mcqs")
                    row = cur.fetchone()
                    cur_mcqs = int(dict(row)["c"] if row else 0)
                if cur_mcqs < exp_mcqs:
                    from scripts.load_seed_data import load_all
                    res = load_all(os.path.join(BASE_DIR, "data"))
                    print(f"[seed-sync] Synced data/*.json into DB: {res}")
        except Exception as e:
            print(f"[seed-sync] warning: {e}")
        try:
            seed_intelligence.seed_intelligence()
        except Exception as e:
            print(f"[seed_intelligence] warning: {e}")
        # Idempotently seed & publish ALL curated CA Final & SPOM trap banks on fresh deploys / expansions (Render + Neon)
        try:
            from scripts.seed_subject_banks import seed_all
            seed_res = seed_all(only_pending=True)
            if seed_res.get("banks") or any(seed_res.get("hygiene", {}).values()):
                print(f"[subject-banks-seed] {seed_res}")
                _CACHE.invalidate_prefix("global:")
            with database.db_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT set_name, COUNT(*) AS c FROM mcqs GROUP BY set_name ORDER BY set_name")
                counts_summary = ", ".join(f"{dict(r)['set_name']}={dict(r)['c']}" for r in cur.fetchall())
            print(f"[startup-subjects] mcqs: {counts_summary}")
        except Exception as e:
            print(f"[subject-banks-seed] warning: {e}")
        try:
            ls = database.get_landing_stats()
            p_ls = {"success": True, "data": ls}
            _CACHE.set("global:landing_stats", p_ls, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_ls, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
            for s_name in (None, 'A', 'B', 'FR', 'AFM', 'AUDIT', 'DT', 'IDT', 'IBS'):
                ch = database.get_chapters(s_name)
                p_ch = {"success": True, "data": ch}
                _CACHE.set(f"global:chapters:{s_name or 'all'}", p_ch, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_ch, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
            for s_name in ('A', 'B'):
                hb = database.get_handbook_content(s_name)
                p_hb = {"success": True, "count": len(hb), "data": hb}
                _CACHE.set(f"global:handbook:{s_name}:all:all", p_hb, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_hb, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
        except Exception as e:
            print(f"[cache-warmup] warning: {e}")

    threading.Thread(target=_seed_and_warm, daemon=True, name="seed-warm-thread").start()

    server_address = ('', port)
    httpd = ThreadingHTTPServer(server_address, SPOMRequestHandler)

    def _graceful_stop(signum, frame):
        print(f"\nReceived signal {signum}, shutting down gracefully...")
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    try:
        signal.signal(signal.SIGTERM, _graceful_stop)
        signal.signal(signal.SIGINT, _graceful_stop)
    except Exception:
        pass
    database.log_startup_admin_counts()
    print(f"============================================================")
    print(f" CA FINAL SPOM HIGH-STAKES EXAM PORTAL")
    print(f" Port: {port} | Root: {PUBLIC_DIR}")
    print(f" Set A: Part I Corporate Laws (70M) + Part II Economic Laws (30M)")
    print(f" Set B: Part I Strategic Cost (50M) + Part II Performance (50M)")
    print(f" Dynamic Shuffling & Provenance Tracking Active")
    print(f"============================================================")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server gracefully...")
        httpd.server_close()

if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    run_server(port)
