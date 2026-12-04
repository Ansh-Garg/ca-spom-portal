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
from datetime import datetime

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import database
import config
import seed_data
import seed_intelligence
from app.observability import metrics

PORT = config.PORT
GOOGLE_CLIENT_ID = config.GOOGLE_CLIENT_ID
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, "public")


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
            "frame-src https://accounts.google.com/gsi/;"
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
        fwd = self.headers.get('X-Forwarded-For', '').split(',')[0].strip()
        return fwd or (self.client_address[0] if self.client_address else '127.0.0.1')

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

    def _serve_static_optimized(self, rel_path):
        """Serve static files from PUBLIC_DIR with ETag, Cache-Control, and gzip (zero DB hits)."""
        clean_rel = rel_path.lstrip("/") or "index.html"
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
        cc = 'no-cache' if ext == '.html' else 'public, max-age=86400'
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

        # 0b. Static files & SPA routes (ZERO DB hits)
        spa_routes = {"/", "/login", "/signup", "/choose-id", "/recover", "/settings", "/privacy", "/terms", "/app", "/contact"}
        if not path.startswith("/api/"):
            target = "/index.html" if (path in spa_routes or path.startswith("/profile/")) else path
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
                "google_client_id": GOOGLE_CLIENT_ID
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
        is_admin = bool(profile and profile.get("role") == "admin")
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
            self.send_json({
                "success": True,
                "authenticated": True,
                "user_id": user_id,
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

        if path in ("/api/dashboard/summary", "/api/v1/dashboard"):
            set_name = query.get('set', ['A'])[0].upper()
            ck = f"user:{user_id}:dash_v1:{set_name}"
            cached = _CACHE.get(ck)
            if cached:
                summary = cached[0]
            else:
                summary = database.get_v1_dashboard(user_id, set_name=set_name)
                _CACHE.set(ck, summary, ttl_sec=45)
            self.send_json({"success": True, "data": summary})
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
                    elapsed = max(0, int((datetime.utcnow() - st_dt).total_seconds()))
                    data['remaining_seconds'] = max(0, int(data.get('duration_seconds') or 10800) - elapsed)
                self.send_json({"success": True, "data": data})
            finally:
                conn.close()
            return

        if path == "/api/mistakes/analytics":
            self.send_json({"success": True, "data": database.get_mistakes_analytics(user_id)})
            return

        if path == "/api/mcqs/duplicates":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            self.send_json({"success": True, "data": database.find_duplicate_mcqs()})
            return

        if path == "/api/admin/overview":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            self.send_json({"success": True, "data": database.get_admin_overview()})
            return

        if path == "/api/admin/system-health":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            hours = int(query.get('hours', [24])[0] or 24)
            self.send_json({"success": True, "data": metrics.get_system_health(window_hours=hours)})
            return

        if path == "/api/admin/item-analysis":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            set_name = query.get('set', ['A'])[0].upper()
            self.send_json({"success": True, "data": database.get_admin_item_analysis(set_name=set_name)})
            return

        if path == "/api/today":
            set_name = query.get('set', ['A'])[0].upper()
            exam_day = query.get('exam_day', ['0'])[0] == '1'
            self.send_json({"success": True, "data": database.get_today_plan(user_id, set_name=set_name, exam_day_override=exam_day)})
            return

        if path == "/api/session/next":
            set_name = query.get('set', ['A'])[0].upper()
            limit = int(query.get('limit', [15])[0] or 15)
            mode = query.get('mode', ['mixed'])[0]
            self.send_json({"success": True, "data": database.get_next_session_queue(user_id, set_name=set_name, limit=limit, mode=mode)})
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
            set_name = query.get('set', ['A'])[0].upper()
            limit = int(query.get('limit', [30])[0] or 30)
            self.send_json({"success": True, "data": database.get_unified_review_queue(user_id, set_name=set_name, limit=limit)})
            return

        if path == "/api/notes":
            q_str = query.get('q', [''])[0]
            t_type = query.get('target_type', [''])[0]
            self.send_json({"success": True, "data": database.get_user_notes(user_id, query=q_str, target_type=t_type)})
            return

        if path == "/api/admin/backup":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            conn = database.get_db_connection()
            cur = conn.cursor()
            backup_payload = {"exported_at": datetime.utcnow().isoformat() + "Z", "tables": {}}
            for tbl in ["chapters", "mcqs", "topics", "handbook_content", "research_records", "syllabus_versions",
                        "users", "attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress",
                        "topic_revisions", "user_preferences"]:
                cur.execute(f"SELECT * FROM {tbl}")
                backup_payload["tables"][tbl] = [dict(r) for r in cur.fetchall()]
            conn.close()
            raw = json.dumps(backup_payload, indent=2, default=str, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Disposition', f'attachment; filename="prepledger_backup_{datetime.utcnow().strftime("%Y%m%d_%H%M%S")}.json"')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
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
            set_name = query.get('set', [None])[0]
            ck = f"global:chapters:{set_name or 'all'}"
            cached = _CACHE.get(ck)
            if cached:
                payload, etag = cached
            else:
                chapters = database.get_chapters(set_name)
                payload = {"success": True, "data": chapters}
                etag = '"' + hashlib.md5(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"'
                _CACHE.set(ck, payload, ttl_sec=300, etag=etag)
            self.send_json(payload, cache_control="private, max-age=60", etag=etag)
            return

        # 3. Question Bank with Rich Filters
        elif path == "/api/mcqs":
            set_name = query.get('set', [None])[0]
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
            set_name = query.get('set', ['A'])[0].upper()
            ck = f"user:{user_id}:coverage:{set_name}"
            cached = _CACHE.get(ck)
            if cached:
                cov = cached[0]
            else:
                cov = database.get_bank_coverage(set_name, user_id=user_id)
                _CACHE.set(ck, cov, ttl_sec=45)
            self.send_json({"success": True, "data": cov, "user_id": user_id})
            return

        # 5. Authentic 100 Marks Mock Generation (Section Weightage + Shuffling)
        elif path == "/api/mock-test":
            set_name = query.get('set', ['A'])[0].upper()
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
                # Define section requirements
                if set_name == 'A':
                    # Part I: Corporate Laws (70 Marks), Part II: Economic Laws (30 Marks)
                    part1_group = "Part I"
                    part2_group = "Part II"
                    if mode == 'quick_blitz':
                        target_p1 = 17 # ~34 marks
                        target_p2 = 8  # ~16 marks
                    elif mode == 'full_mock_70':
                        target_p1 = 49 # 70 marks mix
                        target_p2 = 21 # 30 marks mix
                    else: # Default 50 questions x 2 marks = 100 marks
                        target_p1 = 35 # 35 x 2 = 70 Marks
                        target_p2 = 15 # 15 x 2 = 30 Marks
                else:
                    # Set B: Part I: Cost Management (50M), Part II: Performance Management (50M)
                    part1_group = "Part I"
                    part2_group = "Part II"
                    if mode == 'quick_blitz':
                        target_p1 = 13
                        target_p2 = 12
                    else:
                        target_p1 = 25 # 25 x 2 = 50 Marks
                        target_p2 = 25 # 25 x 2 = 50 Marks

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

                selected_p1 = pick_weighted(all_p1, target_p1)
                selected_p2 = pick_weighted(all_p2, target_p2)

                # Combine and assign section badges
                combined = []
                for q in selected_p1:
                    q_copy = dict(q)
                    q_copy['section_title'] = "Part I: Corporate Laws (70 Marks)" if set_name == 'A' else "Part I: Strategic Cost Management (50 Marks)"
                    combined.append(q_copy)

                for q in selected_p2:
                    q_copy = dict(q)
                    q_copy['section_title'] = "Part II: Economic Laws (30 Marks)" if set_name == 'A' else "Part II: Strategic Performance Management (50 Marks)"
                    combined.append(q_copy)

            # Build safe question payload with option shuffling
            final_questions = []
            for idx, q in enumerate(combined):
                opts = [
                    {"original_key": "A", "text": q['option_a']},
                    {"original_key": "B", "text": q['option_b']},
                    {"original_key": "C", "text": q['option_c']},
                    {"original_key": "D", "text": q['option_d']}
                ]

                # Shuffle options if requested to prevent position memorization
                if shuffle_options:
                    random.shuffle(opts)

                # Re-map to A, B, C, D
                shuffled_opts = {
                    "option_a": opts[0]["text"],
                    "option_b": opts[1]["text"],
                    "option_c": opts[2]["text"],
                    "option_d": opts[3]["text"]
                }
                # Track which shuffled key corresponds to the true correct answer
                correct_orig = q['correct_option'].strip().upper()
                shuffled_correct_key = "A"
                for letter, opt_obj in zip(["A", "B", "C", "D"], opts):
                    if opt_obj["original_key"] == correct_orig:
                        shuffled_correct_key = letter
                        break

                q_safe = {
                    "id": q['id'],
                    "q_index": idx + 1,
                    "set_name": q['set_name'],
                    "section_group": q['section_group'],
                    "section_title": q['section_title'],
                    "chapter_code": q['chapter_code'],
                    "topic": q['topic'],
                    "question": q['question'],
                    "option_a": shuffled_opts["option_a"],
                    "option_b": shuffled_opts["option_b"],
                    "option_c": shuffled_opts["option_c"],
                    "option_d": shuffled_opts["option_d"],
                    "shuffled_correct_key": shuffled_correct_key, # Verified server-side on submit
                    "marks": q.get('marks', 2),
                    "difficulty": q['difficulty'],
                    "source_tag": q.get('source_tag', 'ICAI BoS Module'),
                    "is_case_study": q['is_case_study'],
                    "case_scenario": q['case_scenario'],
                    "is_bookmarked": q.get('is_bookmarked', 0)
                }
                final_questions.append(q_safe)

            duration = 180 if mode != 'quick_blitz' else 45
            total_marks = sum(q['marks'] for q in final_questions)

            self.send_json({
                "success": True,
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
            set_name = query.get('set', ['A'])[0].upper()
            stats = database.get_topic_stats(set_name)
            study_today = database.get_study_today_recommendations(set_name, limit=5, user_id=user_id)
            syllabus = database.get_syllabus_versions(set_name)
            self.send_json({
                "success": True,
                "set_name": set_name,
                "stats": stats,
                "study_today": study_today,
                "syllabus": syllabus[0] if syllabus else None
            })
            return

        # 10. Exam Intelligence Topics (with explainable 0-100 priority scores)
        elif path == "/api/intelligence/topics":
            set_name = query.get('set', [None])[0]
            chapter_code = query.get('chapter', [None])[0]
            priority_level = query.get('priority', [None])[0]
            search = query.get('search', [None])[0]
            topics = database.get_topics(set_name, chapter_code, priority_level, search)
            self.send_json({"success": True, "count": len(topics), "data": topics})
            return

        # 11. Important Topics & Revision Handbook Content (global 5-min TTL cache + ETag)
        elif path == "/api/handbook":
            set_name = query.get('set', ['A'])[0].upper()
            chapter_code = query.get('chapter', [None])[0]
            category = query.get('category', [None])[0]
            ck = f"global:handbook:{set_name}:{chapter_code or 'all'}:{category or 'all'}"
            cached = _CACHE.get(ck)
            if cached:
                payload, etag = cached
            else:
                content = database.get_handbook_content(set_name, chapter_code, category)
                payload = {"success": True, "count": len(content), "data": content}
                etag = '"' + hashlib.md5(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"'
                _CACHE.set(ck, payload, ttl_sec=300, etag=etag)
            self.send_json(payload, cache_control="private, max-age=60", etag=etag)
            return

        # 11b. Interactive Flashcards Deck (with student mastery state)
        elif path == "/api/flashcards":
            set_name = query.get('set', [None])[0]
            chapter_code = query.get('chapter', [None])[0]
            cards = database.get_flashcards(set_name, chapter_code, user_id=user_id)
            self.send_json({"success": True, "count": len(cards), "data": cards, "user_id": user_id})
            return

        # 11c. Instant Limits, Thresholds & Formulas Search
        elif path == "/api/handbook/search":
            set_name = query.get('set', [None])[0]
            q_text = query.get('q', [''])[0].strip()
            results = database.search_handbook_limits(set_name, q_text)
            self.send_json({"success": True, "count": len(results), "data": results})
            return

        # 11d. Exam Readiness Index & Passing Predictor (per-user 45s TTL cache)
        elif path == "/api/readiness":
            set_name = query.get('set', ['A'])[0].upper()
            ck = f"user:{user_id}:readiness:{set_name}"
            cached = _CACHE.get(ck)
            if cached:
                readiness = cached[0]
            else:
                readiness = database.get_exam_readiness(user_id=user_id, set_name=set_name)
                _CACHE.set(ck, readiness, ttl_sec=45)
            self.send_json({"success": True, "data": readiness, "user_id": user_id})
            return

        # 12. My Mistakes Book (supports optional pagination)
        elif path == "/api/mistakes":
            set_name = query.get('set', [None])[0]
            status = query.get('status', [None])[0]
            limit = query.get('limit', [None])[0]
            offset = int(query.get('offset', [0])[0] or 0)
            mistakes = database.get_mistakes_book(set_name, status, user_id=user_id, limit=limit, offset=offset)
            self.send_json({"success": True, "count": len(mistakes), "data": mistakes, "user_id": user_id})
            return

        # 13. Intelligent Practice Engine (10 Modes + Immediate Feedback)
        elif path == "/api/practice/questions":
            set_name = query.get('set', ['A'])[0].upper()
            mode = query.get('mode', ['mixed'])[0]
            chapter_code = query.get('chapter', [None])[0] or query.get('chapters', [None])[0]
            count = int(query.get('count', [10])[0])
            cohort = query.get('cohort', [None])[0]
            shuffle_options = query.get('shuffle_options', ['true'])[0].lower() == 'true'

            questions = database.get_practice_questions(set_name, mode, chapter_code, count, cohort=cohort, user_id=user_id)
            final_qs = []
            for idx, q in enumerate(questions):
                opts = [
                    {"original_key": "A", "text": q['option_a']},
                    {"original_key": "B", "text": q['option_b']},
                    {"original_key": "C", "text": q['option_c']},
                    {"original_key": "D", "text": q['option_d']}
                ]
                if shuffle_options:
                    random.shuffle(opts)

                shuffled_opts = {
                    "option_a": opts[0]["text"],
                    "option_b": opts[1]["text"],
                    "option_c": opts[2]["text"],
                    "option_d": opts[3]["text"]
                }
                correct_orig = q['correct_option'].strip().upper()
                shuffled_correct_key = "A"
                for letter, opt_obj in zip(["A", "B", "C", "D"], opts):
                    if opt_obj["original_key"] == correct_orig:
                        shuffled_correct_key = letter
                        break

                # Map why_incorrect rationale to match shuffled option positions
                why_incorrect_mapped = {}
                for letter, opt_obj in zip(["A", "B", "C", "D"], opts):
                    orig_k = opt_obj["original_key"].lower()
                    why_incorrect_mapped[f"why_incorrect_{letter.lower()}"] = q.get(f"why_incorrect_{orig_k}", "")

                q_safe = {
                    "id": q['id'],
                    "q_index": idx + 1,
                    "set_name": q['set_name'],
                    "section_group": q['section_group'],
                    "chapter_code": q['chapter_code'],
                    "topic": q['topic'],
                    "subtopic": q.get('subtopic', ''),
                    "question": q['question'],
                    "option_a": shuffled_opts["option_a"],
                    "option_b": shuffled_opts["option_b"],
                    "option_c": shuffled_opts["option_c"],
                    "option_d": shuffled_opts["option_d"],
                    "correct_option": shuffled_correct_key,
                    "marks": q.get('marks', 2),
                    "explanation": q.get('explanation', ''),
                    "why_incorrect_a": why_incorrect_mapped["why_incorrect_a"],
                    "why_incorrect_b": why_incorrect_mapped["why_incorrect_b"],
                    "why_incorrect_c": why_incorrect_mapped["why_incorrect_c"],
                    "why_incorrect_d": why_incorrect_mapped["why_incorrect_d"],
                    "section_ref": q.get('section_ref', ''),
                    "exam_tip": q.get('exam_tip', ''),
                    "source_tag": q.get('source_tag', 'ICAI BoS Module'),
                    "difficulty": q.get('difficulty', 'Moderate'),
                    "is_case_study": q.get('is_case_study', 0),
                    "case_scenario": q.get('case_scenario', ''),
                    "is_bookmarked": q.get('is_bookmarked', 0),
                    "mistake_count": q.get('mistake_count', 0),
                    "mistake_status": q.get('mistake_status', '')
                }
                final_qs.append(q_safe)

            self.send_json({
                "success": True,
                "set_name": set_name,
                "mode": mode,
                "count": len(final_qs),
                "questions": final_qs
            })
            return

        # 14. Research Records & Audit Log
        elif path == "/api/research/logs":
            set_name = query.get('set', [None])[0]
            source_type = query.get('source_type', [None])[0]
            records = database.get_research_records(set_name, source_type)
            self.send_json({"success": True, "count": len(records), "data": records})
            return

        # 15. Syllabus & Amendment Status
        elif path == "/api/syllabus/status":
            set_name = query.get('set', [None])[0]
            versions = database.get_syllabus_versions(set_name)
            self.send_json({"success": True, "data": versions})
            return

        # Serve SPA routes cleanly via public/index.html, or static files
        spa_routes = {"/", "/login", "/signup", "/choose-id", "/recover", "/settings", "/privacy", "/terms", "/app", "/contact"}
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
        is_admin = bool(profile and profile.get("role") == "admin")
        self._current_user_id = user_id or 'default'

        if path.startswith("/api/") and path not in PUBLIC_POST_PATHS:
            if not sess or not profile:
                self.send_json({"success": False, "error": "Authentication required"}, status_code=401)
                return
            if not self.verify_csrf(sess):
                self.send_json({"success": False, "error": "Invalid or missing CSRF token"}, status_code=403)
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
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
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

            set_name = data.get('set_name', 'A').upper()
            mode = data.get('mode', 'full_mock_50')
            time_taken_seconds = int(data.get('time_taken_seconds', 0))

            submitted_questions = data.get('questions', [])
            user_responses = data.get('responses', {})
            correct_keys_map = data.get('correct_keys', {})

            evaluated_items = []
            total_score = 0.0
            max_marks = 0.0
            correct_count = 0
            incorrect_count = 0
            unattempted_count = 0

            part1_score = 0.0
            part1_max = 0.0
            part2_score = 0.0
            part2_max = 0.0
            chapter_breakdown = {}

            if submitted_questions:
                total_questions = len(submitted_questions)
                for idx, q_item in enumerate(submitted_questions):
                    q_id = q_item.get('id')
                    mcq_db = database.get_mcq_by_id(q_id, user_id=user_id) if q_id else None

                    marks = float(q_item.get('marks') or (mcq_db.get('marks', 2) if mcq_db else 2))
                    max_marks += marks

                    ch_code = q_item.get('chapter_code') or (mcq_db.get('chapter_code', 'GEN') if mcq_db else 'GEN')
                    sec_group = q_item.get('section_group') or (mcq_db.get('section_group', '') if mcq_db else '')
                    is_part1 = "Part I" in sec_group

                    if is_part1:
                        part1_max += marks
                    else:
                        part2_max += marks

                    if ch_code not in chapter_breakdown:
                        chapter_breakdown[ch_code] = {
                            "name": ch_code,
                            "section_group": sec_group,
                            "total": 0, "correct": 0, "incorrect": 0, "unattempted": 0, "score": 0.0, "max_marks": 0.0
                        }
                    chapter_breakdown[ch_code]["total"] += 1
                    chapter_breakdown[ch_code]["max_marks"] += marks

                    # Exact options presented to candidate during exam (PRESERVED 100% WITHOUT RESHUFFLE)
                    opt_a = q_item.get('option_a') or (mcq_db.get('option_a', '') if mcq_db else '')
                    opt_b = q_item.get('option_b') or (mcq_db.get('option_b', '') if mcq_db else '')
                    opt_c = q_item.get('option_c') or (mcq_db.get('option_c', '') if mcq_db else '')
                    opt_d = q_item.get('option_d') or (mcq_db.get('option_d', '') if mcq_db else '')

                    opts_dict = {'A': opt_a, 'B': opt_b, 'C': opt_c, 'D': opt_d}

                    # Determine selected answer and correct answer for this presentation
                    user_sel = (q_item.get('user_selected_key') or user_responses.get(str(q_id), '') or '').strip().upper()
                    correct_key = (q_item.get('shuffled_correct_key') or correct_keys_map.get(str(q_id)) or (mcq_db.get('correct_option', 'A') if mcq_db else 'A')).strip().upper()

                    is_attempted = bool(user_sel and user_sel in ['A', 'B', 'C', 'D'])
                    is_correct = bool(is_attempted and user_sel == correct_key)

                    selected_text = opts_dict.get(user_sel, '') if is_attempted else None
                    correct_text = opts_dict.get(correct_key, '')

                    # Map selected option back to database canonical key for Mistakes Book
                    orig_sel_key = user_sel if is_attempted else None
                    if is_attempted and mcq_db and selected_text:
                        for db_k in ['A', 'B', 'C', 'D']:
                            if mcq_db.get(f'option_{db_k.lower()}') == selected_text:
                                orig_sel_key = db_k
                                break

                    if is_attempted:
                        if is_correct:
                            total_score += marks
                            correct_count += 1
                            chapter_breakdown[ch_code]["correct"] += 1
                            chapter_breakdown[ch_code]["score"] += marks
                            if is_part1:
                                part1_score += marks
                            else:
                                part2_score += marks
                        else:
                            incorrect_count += 1
                            chapter_breakdown[ch_code]["incorrect"] += 1
                    else:
                        unattempted_count += 1
                        chapter_breakdown[ch_code]["unattempted"] += 1

                    evaluated_items.append({
                        "id": q_id,
                        "q_index": idx + 1,
                        "question": q_item.get('question') or (mcq_db.get('question', '') if mcq_db else ''),
                        "section_group": sec_group,
                        "chapter_code": ch_code,
                        "topic": q_item.get('topic') or (mcq_db.get('topic', '') if mcq_db else ''),
                        "option_a": opt_a,
                        "option_b": opt_b,
                        "option_c": opt_c,
                        "option_d": opt_d,
                        "selected_option": user_sel if is_attempted else None,
                        "selected_text": selected_text,
                        "correct_option": correct_key,
                        "correct_text": correct_text,
                        "canonical_selected_option": orig_sel_key,
                        "is_correct": is_correct,
                        "is_attempted": is_attempted,
                        "marks_awarded": marks if is_correct else 0.0,
                        "max_marks": marks,
                        "explanation": mcq_db.get('explanation', '') if mcq_db else '',
                        "section_ref": mcq_db.get('section_ref', '') if mcq_db else '',
                        "exam_tip": mcq_db.get('exam_tip', '') if mcq_db else '',
                        "source_tag": q_item.get('source_tag') or (mcq_db.get('source_tag', 'ICAI BoS Module') if mcq_db else 'ICAI BoS Module'),
                        "is_bookmarked": mcq_db.get('is_bookmarked', 0) if mcq_db else 0
                    })
            else:
                # Fallback if client sent only user_responses map
                question_ids = list(user_responses.keys())
                total_questions = len(question_ids)
                for idx, q_id_str in enumerate(question_ids):
                    try:
                        q_id = int(q_id_str)
                    except ValueError:
                        continue
                    mcq = database.get_mcq_by_id(q_id)
                    if not mcq:
                        continue

                    marks = mcq.get('marks', 2)
                    max_marks += marks
                    ch_code = mcq.get('chapter_code', 'GEN')
                    sec_group = mcq.get('section_group', '')
                    is_part1 = "Part I" in sec_group

                    if is_part1:
                        part1_max += marks
                    else:
                        part2_max += marks

                    if ch_code not in chapter_breakdown:
                        chapter_breakdown[ch_code] = {
                            "name": ch_code, "section_group": sec_group,
                            "total": 0, "correct": 0, "incorrect": 0, "unattempted": 0, "score": 0.0, "max_marks": 0.0
                        }
                    chapter_breakdown[ch_code]["total"] += 1
                    chapter_breakdown[ch_code]["max_marks"] += marks

                    user_ans = (user_responses.get(q_id_str) or '').strip().upper()
                    correct_clean = correct_keys_map.get(q_id_str, mcq.get('correct_option', 'A')).strip().upper()
                    is_attempted = bool(user_ans and user_ans in ['A', 'B', 'C', 'D'])
                    is_correct = bool(is_attempted and user_ans == correct_clean)

                    if is_attempted:
                        if is_correct:
                            total_score += marks
                            correct_count += 1
                            chapter_breakdown[ch_code]["correct"] += 1
                            chapter_breakdown[ch_code]["score"] += marks
                            if is_part1: part1_score += marks
                            else: part2_score += marks
                        else:
                            incorrect_count += 1
                            chapter_breakdown[ch_code]["incorrect"] += 1
                    else:
                        unattempted_count += 1
                        chapter_breakdown[ch_code]["unattempted"] += 1

                    evaluated_items.append({
                        "id": mcq['id'],
                        "q_index": idx + 1,
                        "question": mcq['question'],
                        "section_group": sec_group,
                        "chapter_code": ch_code,
                        "topic": mcq['topic'],
                        "option_a": mcq['option_a'],
                        "option_b": mcq['option_b'],
                        "option_c": mcq['option_c'],
                        "option_d": mcq['option_d'],
                        "selected_option": user_ans if is_attempted else None,
                        "selected_text": mcq.get(f"option_{user_ans.lower()}") if is_attempted else None,
                        "correct_option": correct_clean,
                        "correct_text": mcq.get(f"option_{correct_clean.lower()}"),
                        "canonical_selected_option": user_ans if is_attempted else None,
                        "is_correct": is_correct,
                        "is_attempted": is_attempted,
                        "marks_awarded": marks if is_correct else 0.0,
                        "max_marks": marks,
                        "explanation": mcq['explanation'],
                        "section_ref": mcq['section_ref'],
                        "exam_tip": mcq['exam_tip'],
                        "source_tag": mcq.get('source_tag', 'ICAI BoS Module'),
                        "is_bookmarked": mcq.get('is_bookmarked', 0)
                    })

            # Percentage computed strictly on total possible exam marks (e.g. 100 Marks)
            percentage = round((total_score / max_marks * 100), 2) if max_marks > 0 else 0.0
            passed = bool(total_score >= (max_marks * 0.50)) # Mandatory 50% passing threshold

            # Result record prepared for database and client
            result_record = {
                "set_name": set_name,
                "mode": mode,
                "total_questions": total_questions,
                "attempted": correct_count + incorrect_count,
                "unattempted": unattempted_count,
                "correct": correct_count,
                "incorrect": incorrect_count,
                "score": round(total_score, 1),
                "max_marks": round(max_marks, 1),
                "percentage": percentage,
                "passed": passed,
                "time_taken_seconds": time_taken_seconds,
                "breakdown": {
                    "part1": {"score": round(part1_score, 1), "max_marks": round(part1_max, 1), "percentage": round((part1_score/part1_max*100) if part1_max>0 else 0, 1)},
                    "part2": {"score": round(part2_score, 1), "max_marks": round(part2_max, 1), "percentage": round((part2_score/part2_max*100) if part2_max>0 else 0, 1)},
                    "chapters": chapter_breakdown
                },
                "responses": [
                    {
                        "id": it["id"],
                        "is_attempted": it["is_attempted"],
                        "is_correct": it["is_correct"],
                        "selected_option": it.get("canonical_selected_option") or it.get("selected_option")
                    } for it in evaluated_items
                ]
            }

            saved_attempt = database.save_attempt(
                result_record,
                user_id=user_id,
                client_event_id=data.get('client_event_id')
            )
            _invalidate_user_cache(user_id)

            self.send_json({
                "success": True,
                "attempt_id": saved_attempt['id'],
                "result": {
                    "set_name": set_name,
                    "mode": mode,
                    "total_questions": total_questions,
                    "attempted": correct_count + incorrect_count,
                    "unattempted": unattempted_count,
                    "correct": correct_count,
                    "incorrect": incorrect_count,
                    "score": round(total_score, 1),
                    "max_marks": round(max_marks, 1),
                    "percentage": percentage,
                    "passed": passed,
                    "time_taken_seconds": time_taken_seconds,
                    "sectional_breakdown": {
                        "part1": {"score": round(part1_score, 1), "max_marks": round(part1_max, 1), "percentage": round((part1_score/part1_max*100) if part1_max>0 else 0, 1)},
                        "part2": {"score": round(part2_score, 1), "max_marks": round(part2_max, 1), "percentage": round((part2_score/part2_max*100) if part2_max>0 else 0, 1)}
                    },
                    "chapter_breakdown": chapter_breakdown,
                    "questions": evaluated_items,
                    "responses": evaluated_items
                }
            })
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
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required for bulk upload."}, status_code=403)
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
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required for Research Ingestion."}, status_code=403)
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
            allowed, retry_sec = database.check_rate_limit(f"google_ip:{ip}", max_attempts=15)
            if not allowed:
                self.send_json({"success": False, "error": f"Too many attempts. Try again in {retry_sec}s."}, status_code=429)
                return
            try:
                data = json.loads(body_bytes.decode('utf-8'))
                credential = (data.get('credential') or '').strip()
                remember_me = bool(data.get('remember_me', True))
                guest_user_id = sess["user_id"] if sess and not sess["user_id"].startswith("g_") else (data.get('guest_user_id') or '').strip()
                merge_guest = bool(data.get('merge_guest', True))

                if not credential:
                    self.send_json({"success": False, "error": "Missing Google credential token."}, status_code=400)
                    return

                token_info = None
                try:
                    from google.oauth2 import id_token as google_id_token
                    from google.auth.transport import requests as google_requests
                    token_info = google_id_token.verify_oauth2_token(
                        credential,
                        google_requests.Request(),
                        GOOGLE_CLIENT_ID or None
                    )
                except ImportError:
                    verify_url = f"https://oauth2.googleapis.com/tokeninfo?id_token={urllib.parse.quote(credential)}"
                    req = urllib.request.Request(verify_url, method='GET')
                    with urllib.request.urlopen(req, timeout=8) as resp:
                        token_info = json.loads(resp.read().decode('utf-8'))

                if token_info.get('iss') not in ('accounts.google.com', 'https://accounts.google.com'):
                    self.send_json({"success": False, "error": "Invalid Google token issuer."}, status_code=401)
                    return

                if GOOGLE_CLIENT_ID and token_info.get('aud') != GOOGLE_CLIENT_ID:
                    self.send_json({"success": False, "error": "Google token audience mismatch."}, status_code=403)
                    return

                email_verified = str(token_info.get('email_verified', '')).lower() in ('true', '1')
                if not email_verified:
                    self.send_json({"success": False, "error": "Google email must be verified."}, status_code=403)
                    return

                google_sub = token_info.get('sub')
                if not google_sub:
                    self.send_json({"success": False, "error": "Invalid Google ID token."}, status_code=401)
                    return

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
                database.log_auth_event(target_uid, "google_login", ip, ua, {"merged_guest": merged})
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
                    "needs_handle": bool(profile.get("needs_handle")),
                    "suggested_handle": profile.get("suggested_handle"),
                    "merged": merged
                }, extra_cookies=cookies)
            except urllib.error.HTTPError:
                database.record_auth_attempt(f"google_ip:{ip}", "google", success=False)
                self.send_json({"success": False, "error": "Google token verification failed or expired."}, status_code=401)
            except Exception as e:
                self.send_json({"success": False, "error": f"Google verification error: {str(e)}"}, status_code=401)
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

                profile = database.create_guest_account(
                    password=password or None,
                    custom_id=requested_id or None,
                    name="Guest Student"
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
                if err:
                    database.record_auth_attempt(f"login_ip:{ip}", "login", success=False)
                    if identifier:
                        database.record_auth_attempt(f"login_id:{identifier.lower()}", "login", success=False)
                    database.log_auth_event(None, "login_failed", ip, ua, {"identifier": identifier[:32]})
                    self.send_json({"success": False, "error": "Incorrect ID or password"}, status_code=401)
                    return

                database.record_auth_attempt(f"login_ip:{ip}", "login", success=True)
                if identifier:
                    database.record_auth_attempt(f"login_id:{identifier.lower()}", "login", success=True)

                target_uid = profile['user_id']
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

        # 17. Set / Update Password + Invalidate All Other Sessions
        elif path == "/api/auth/set-password":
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
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            confirm_handle = re.sub(r'^@+', '', (data.get('confirm_handle') or '').strip()).lower()
            expected = (profile.get('handle_lower') or profile.get('handle') or user_id).lower()
            if not confirm_handle or confirm_handle != expected:
                self.send_json({"success": False, "error": "Handle confirmation does not match."}, status_code=400)
                return
            database.delete_user_account(user_id)
            self.send_json({"success": True}, extra_cookies=self.clear_session_cookies_headers())
            return

        elif path == "/api/admin/mcq/approve":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            mcq_id = int(data.get('mcq_id', 0))
            approve = bool(data.get('approve', True))
            reject_reason = (data.get('reject_reason') or '').strip()
            ok = database.approve_pending_mcq(mcq_id, approve=approve, reject_reason=reject_reason)
            if ok:
                _invalidate_global_cache()
            self.send_json({"success": ok})
            return

        elif path == "/api/admin/report/resolve":
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            corr_opt = (data.get('corrected_option') or '').strip().upper() or None
            ok = database.resolve_question_report(
                int(data.get('report_id', 0)),
                status=data.get('status', 'resolved'),
                admin_notes=data.get('admin_notes', ''),
                corrected_option=corr_opt
            )
            if ok:
                _CACHE.invalidate_prefix("user:")
            if ok and corr_opt:
                _invalidate_global_cache()
            self.send_json({"success": ok})
            return

        elif path == "/api/user/preferences":
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
            prefs = database.save_user_preferences(user_id, data)
            _invalidate_user_cache(user_id)
            self.send_json({"success": True, "data": prefs})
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
            if not is_admin:
                self.send_json({"success": False, "error": "Admin access required"}, status_code=403)
                return
            _CACHE.clear()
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
        is_admin = bool(profile.get("role") == "admin")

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
            seed_intelligence.seed_intelligence()
        except Exception as e:
            print(f"[seed_intelligence] warning: {e}")
        try:
            ls = database.get_landing_stats()
            p_ls = {"success": True, "data": ls}
            _CACHE.set("global:landing_stats", p_ls, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_ls, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
            for s_name in (None, 'A', 'B'):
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
