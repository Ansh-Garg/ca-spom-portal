"""GET route handler mixin (public, learning, study-room, and admin read endpoints)."""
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
import secrets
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

class GetRoutesMixin:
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

        if path == "/api/admin/content/academic-report":
            if not self._require_permission("content.review", sess, profile):
                return
            from app.domain.academic_quality import build_coverage_matrix, detect_duplicates
            with database.db_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT * FROM chapters ORDER BY set_name, code")
                ch_rows = [dict(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM mcqs WHERE COALESCE(visibility, 'global') = 'global' ORDER BY id ASC")
                mcq_rows = [dict(r) for r in cur.fetchall()]
            dups = detect_duplicates(mcq_rows, jaccard_threshold=0.72)
            matrix = build_coverage_matrix(ch_rows, mcq_rows, duplicate_pairs=dups)
            matrix.pop("scored", None)
            self.send_json({"success": True, "data": matrix})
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

        # 12b. Conceptual Framework Summary (single source of truth across all 8 papers)
        elif path == "/api/conceptual/summary":
            self.send_json({"success": True, "data": database.get_conceptual_summary(user_id=user_id)})
            return

        # 13. Intelligent Practice Engine (10 Modes + Conceptual + Last-Mile Revision + Academic Filters)
        elif path == "/api/practice/questions":
            sid, set_name, _ = self._resolve_subject_from_query(query, path)
            mode = query.get('mode', ['mixed'])[0]
            scope = query.get('scope', ['subject'])[0]
            chapter_code = query.get('chapter', [None])[0] or query.get('chapters', [None])[0]
            count = int(query.get('count', [10])[0])
            cohort = query.get('cohort', [None])[0]
            trap_category = (query.get('trap_category', [''])[0] or '').strip() or None
            question_type = (query.get('question_type', [''])[0] or '').strip() or None
            cog_raw = (query.get('cognitive_level', [''])[0] or '').strip()
            cognitive_level = int(cog_raw) if cog_raw.isdigit() else None
            amendment_only = (query.get('amendment_only', ['0'])[0] or '').strip().lower() in ('1', 'true', 'yes')
            shuffle_options = query.get('shuffle_options', ['true'])[0].lower() == 'true'

            questions = database.get_practice_questions(
                set_name, mode, chapter_code, count, cohort=cohort, user_id=user_id, scope=scope,
                trap_category=trap_category, question_type=question_type,
                cognitive_level=cognitive_level, amendment_only=amendment_only,
            )
            drill_label = 'ALL' if (scope == 'all' and mode in ('conceptual', 'conceptual_due')) else set_name
            drill_sid, final_qs = database.create_server_drill_session(
                user_id=user_id,
                set_name=drill_label,
                mode=mode,
                questions=questions,
                shuffle_options=shuffle_options,
            )
            self.send_json({
                "success": True,
                "session_id": drill_sid,
                "subject_id": sid,
                "set_name": drill_label,
                "mode": mode,
                "scope": scope,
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

