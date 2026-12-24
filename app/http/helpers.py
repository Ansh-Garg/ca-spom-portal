"""Core HTTP handler mixin: auth/session cookies, CSRF, RBAC, step-up, gzip/ETag static serving."""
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
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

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

from app.http.runtime import (
    PORT, GOOGLE_CLIENT_ID, BASE_DIR, PUBLIC_DIR, PRIVATE_ADMIN_DIR,
    _CACHE, _check_admin_rate_limit, _invalidate_user_cache, _invalidate_global_cache,
)

class HandlerHelpersMixin:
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
        is_hashed_chunk = clean_rel.startswith('dist/src/chunk-') and ext == '.js'
        default_cc = 'public, max-age=31536000, immutable' if is_hashed_chunk else ('no-cache' if ext == '.html' else 'public, max-age=86400')
        cc = cache_control or default_cc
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

