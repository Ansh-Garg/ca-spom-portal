"""POST and DELETE route handler mixin (auth, practice/mocks, study-room, and admin mutations)."""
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

class PostRoutesMixin:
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

