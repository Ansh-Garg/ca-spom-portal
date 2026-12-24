"""Admin Console queries, moderation, MCQ edit/delete versioning, audit logs, security & funnel metrics."""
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

def get_admin_overview():
    """Admin metrics: user count, active today, failed-login spikes, pending review MCQs, reports & duplicates."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS c FROM users WHERE user_id != 'default'")
        total_users = cursor.fetchone()['c']
        cursor.execute("SELECT COUNT(*) AS c FROM users WHERE user_id != 'default' AND CAST(last_login_at AS DATE) = CURRENT_DATE")
        active_today = cursor.fetchone()['c']
        cursor.execute("SELECT key, kind, fail_count, updated_at FROM login_attempts WHERE fail_count >= 3 ORDER BY updated_at DESC LIMIT 20")
        spike_rows = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT id, set_name, chapter_code, topic, question, created_by_user_id FROM mcqs WHERE visibility = 'pending_review'")
        pending_mcqs = [dict(r) for r in cursor.fetchall()]
        cursor.execute("""
            SELECT qr.*, m.question AS mcq_question, m.set_name, m.chapter_code, u.handle
            FROM question_reports qr
            JOIN mcqs m ON qr.mcq_id = m.id
            LEFT JOIN users u ON qr.user_id = u.user_id
            WHERE qr.status = 'open'
            ORDER BY qr.created_at DESC LIMIT 50
        """)
        open_reports = [dict(r) for r in cursor.fetchall()]
        dups = find_duplicate_mcqs()
        return {
            "total_users": total_users,
            "active_today": active_today,
            "failed_login_spikes": len(spike_rows),
            "spike_details": spike_rows,
            "pending_mcqs": pending_mcqs,
            "open_reports": open_reports,
            "duplicate_mcqs": dups,
        }
    finally:
        conn.close()


def approve_pending_mcq(mcq_id, approve=True, reject_reason=None):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        new_vis = "global" if approve else "rejected"
        cursor.execute("UPDATE mcqs SET visibility = ?, rejected_reason = ? WHERE id = ?", (new_vis, None if approve else (reject_reason or "Rejected by admin"), mcq_id))
        updated = cursor.rowcount > 0
        conn.commit()
        return updated
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def resolve_question_report(report_id, status='resolved', admin_notes='', corrected_option=None):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id, mcq_id FROM question_reports WHERE id = ?", (int(report_id),))
        rep = cursor.fetchone()
        if not rep:
            return False
        mcq_id = int(rep['mcq_id'])
        reporter_uid = rep['user_id']

        cursor.execute(
            "UPDATE question_reports SET status = ?, admin_notes = ?, resolved_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, admin_notes, int(report_id))
        )

        if corrected_option and corrected_option.upper() in ('A', 'B', 'C', 'D'):
            new_opt = corrected_option.upper()
            cursor.execute("UPDATE mcqs SET correct_option = ?, visibility = 'global' WHERE id = ?", (new_opt, mcq_id))
            # Re-score affected attempt_events & question_state for this MCQ
            cursor.execute("UPDATE attempt_events SET is_correct = CASE WHEN UPPER(COALESCE(selected_option,'')) = ? THEN 1 ELSE 0 END WHERE question_id = ?", (new_opt, mcq_id))
            cursor.execute("""
                UPDATE question_state
                SET last_result = CASE WHEN EXISTS (
                    SELECT 1 FROM attempt_events ae WHERE ae.user_id = question_state.user_id AND ae.question_id = ? AND ae.is_correct = 1
                ) THEN 'correct' ELSE 'incorrect' END
                WHERE question_id = ?
            """, (mcq_id, mcq_id))
            cursor.execute(
                "INSERT INTO notifications (user_id, message) VALUES (?, ?)",
                (reporter_uid, f"MCQ #{mcq_id} answer key was updated to Option {new_opt} based on your report. Affected attempts were re-scored.")
            )
        elif status == 'fixed':
            cursor.execute("UPDATE mcqs SET visibility = 'global' WHERE id = ?", (mcq_id,))
            cursor.execute(
                "INSERT INTO notifications (user_id, message) VALUES (?, ?)",
                (reporter_uid, f"MCQ #{mcq_id} was reviewed and marked fixed.")
            )

        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def find_duplicate_mcqs():
    """Detect potential duplicate MCQs by normalized question prefix."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, set_name, chapter_code, question FROM mcqs WHERE visibility != 'rejected' OR visibility IS NULL")
        seen = {}
        dups = []
        for r in cursor.fetchall():
            norm = re.sub(r'[^a-z0-9]+', '', (r['question'] or '').lower())[:90]
            if not norm:
                continue
            if norm in seen:
                dups.append({"original_id": seen[norm], "duplicate_id": r['id'], "set_name": r['set_name'], "chapter_code": r['chapter_code'], "snippet": (r['question'] or '')[:100]})
            else:
                seen[norm] = r['id']
        return dups[:50]
    finally:
        conn.close()


def flag_amendment(mcq_id, amendment_date='', amendment_note='', review_status=None):
    """Update MCQ amendment notice and/or review verification status."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        fields = []
        params = []
        if amendment_date is not None:
            fields.append("amendment_date = ?")
            params.append(amendment_date.strip() or None)
        if amendment_note is not None:
            fields.append("amendment_note = ?")
            params.append(amendment_note.strip() or None)
        if review_status in ('Draft', 'Reviewed', 'Verified'):
            fields.append("review_status = ?")
            params.append(review_status)
            if review_status == 'Verified':
                fields.append("verified_at = ?")
                params.append(_utcnow().date().isoformat())
        if not fields:
            return False
        params.append(int(mcq_id))
        cursor.execute(f"UPDATE mcqs SET {', '.join(fields)} WHERE id = ?", tuple(params))
        ok = cursor.rowcount > 0
        conn.commit()
        return ok
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_admin_item_analysis(set_name='A', limit=50):
    """Aggregate anonymous attempt_events per MCQ and flag suspicious items (n >= 20)."""
    set_name = (set_name or 'A').upper()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT m.id, m.chapter_code, m.question AS question_text, m.correct_option, m.option_a, m.option_b, m.option_c, m.option_d,
                   ae.selected_option, ae.is_correct
            FROM attempt_events ae
            JOIN mcqs m ON m.id = ae.question_id
            LEFT JOIN users u ON u.user_id = ae.user_id
            WHERE m.set_name = ? AND COALESCE(u.is_internal, 0) = 0
        """, (set_name,))
        grouped = {}
        key_map = {'A': 0, 'B': 1, 'C': 2, 'D': 3}
        for r in cursor.fetchall():
            qid = r['id']
            if qid not in grouped:
                c_idx = 0
                for idx, opt_col in enumerate(('option_a', 'option_b', 'option_c', 'option_d')):
                    if r[opt_col] == r['correct_option']:
                        c_idx = idx
                        break
                grouped[qid] = {
                    "id": qid,
                    "chapter_code": r['chapter_code'],
                    "question_text": (r['question_text'] or '')[:140],
                    "correct_idx": c_idx,
                    "events": [],
                }
            sel_raw = str(r['selected_option'] or '').strip().upper()
            sel_idx = key_map.get(sel_raw)
            grouped[qid]["events"].append({"selected_option": sel_idx, "is_correct": bool(r['is_correct'])})

        results = []
        for qid, g in grouped.items():
            analysis = _domain_analyze_question_item(g["events"], g["correct_idx"])
            if analysis["n"] >= 5:
                results.append({
                    "question_id": qid,
                    "chapter_code": g["chapter_code"],
                    "question_preview": g["question_text"],
                    **analysis,
                })
        results.sort(key=lambda x: (not x["flagged"], -x["n"]))
        return results[: int(limit or 50)]
    finally:
        conn.close()


def log_admin_audit(actor_user_id, actor_handle, action, target_type=None, target_id=None, before=None, after=None, reason=None, ip=None, user_agent=None):
    """Append an immutable entry to admin_audit_log."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO admin_audit_log (actor_user_id, actor_handle, action, target_type, target_id, before_json, after_json, reason, ip, user_agent)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            actor_user_id,
            actor_handle,
            action,
            target_type,
            str(target_id) if target_id is not None else None,
            json.dumps(before, default=str) if before is not None else None,
            json.dumps(after, default=str) if after is not None else None,
            reason,
            ip,
            (user_agent or '')[:250],
        ))
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def log_startup_admin_counts():
    """Log how many owners and admins exist at startup (zero secrets)."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT role, COUNT(*) AS c FROM users WHERE role IN ('owner', 'admin') GROUP BY role")
        counts = {r['role']: int(r['c']) for r in cursor.fetchall()}
        print(f"[STARTUP] RBAC accounts: owners={counts.get('owner', 0)}, admins={counts.get('admin', 0)}")
    except Exception as e:
        print(f"[STARTUP] RBAC count check skipped: {e}")
    finally:
        conn.close()


def bootstrap_owner(user_id, token, ip=None, user_agent=None):
    """Promote user_id to 'owner' using one-time ADMIN_BOOTSTRAP_TOKEN while zero owners exist."""
    if not config.ADMIN_BOOTSTRAP_TOKEN:
        return False, "Bootstrap token is not configured."
    if not token or not secrets.compare_digest(token.strip(), config.ADMIN_BOOTSTRAP_TOKEN):
        log_admin_audit(user_id, user_id, "admin.bootstrap_denied", "user", user_id, reason="invalid_token", ip=ip, user_agent=user_agent)
        return False, "Invalid bootstrap token."

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT flag_value FROM system_flags WHERE flag_key = 'owner_bootstrap_consumed'")
        flag = cursor.fetchone()
        if flag and flag['flag_value'] == '1':
            return False, "Bootstrap token has already been consumed."

        cursor.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'owner'")
        cnt = cursor.fetchone()
        if int(cnt['c'] if isinstance(cnt, dict) else cnt[0]) > 0:
            return False, "An owner already exists."

        cursor.execute("UPDATE users SET role = 'owner', is_internal = 1 WHERE user_id = ?", (user_id,))
        if cursor.rowcount == 0:
            return False, "User not found."
        cursor.execute("""
            INSERT INTO system_flags (flag_key, flag_value, updated_by, updated_at)
            VALUES ('owner_bootstrap_consumed', '1', ?, CURRENT_TIMESTAMP)
            ON CONFLICT (flag_key) DO UPDATE SET flag_value = '1', updated_by = excluded.updated_by, updated_at = CURRENT_TIMESTAMP
        """, (user_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    log_admin_audit(user_id, user_id, "admin.bootstrap", "user", user_id, after={"role": "owner"}, ip=ip, user_agent=user_agent)
    return True, "Owner role granted."


def set_user_role(actor_user_id, actor_handle, target_user_id, new_role, reason="", ip=None, user_agent=None):
    """Owner-only role assignment with last-owner protection."""
    new_role = (new_role or "").strip().lower()
    if new_role not in ("owner", "admin", "user"):
        return False, "Invalid role."
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT role FROM users WHERE user_id = ?", (actor_user_id,))
        act = cursor.fetchone()
        if not act or (act['role'] or 'user').lower() != 'owner':
            return False, "Only an owner can change roles."

        cursor.execute("SELECT role FROM users WHERE user_id = ?", (target_user_id,))
        tgt = cursor.fetchone()
        if not tgt:
            return False, "Target user not found."
        old_role = (tgt['role'] or 'user').lower()
        if old_role == 'owner' and new_role != 'owner':
            cursor.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'owner'")
            cnt = cursor.fetchone()
            if int(cnt['c'] if isinstance(cnt, dict) else cnt[0]) <= 1:
                return False, "Cannot demote the last owner."

        is_int = 1 if new_role in ("owner", "admin") else 0
        cursor.execute(
            "UPDATE users SET role = ?, is_internal = CASE WHEN ? = 1 THEN 1 ELSE is_internal END WHERE user_id = ?",
            (new_role, is_int, target_user_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    log_admin_audit(actor_user_id, actor_handle, "user.role_change", "user", target_user_id, before={"role": old_role}, after={"role": new_role}, reason=reason, ip=ip, user_agent=user_agent)
    return True, "Role updated."


def _check_actor_can_manage(cursor, actor_id, target_user_id):
    """Return (ok, error_msg) enforcing strict role hierarchy and no self-action."""
    from app.domain.permissions import can_manage
    if not target_user_id or actor_id == target_user_id:
        return False, "Cannot perform this action on your own account."
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (actor_id,))
    a_row = cursor.fetchone()
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (target_user_id,))
    t_row = cursor.fetchone()
    if not t_row:
        return False, "Target user not found."
    a_role = (a_row["role"] if a_row else "user") or "user"
    t_role = (t_row["role"] or "user")
    if not can_manage(a_role, t_role):
        return False, f"Insufficient role hierarchy: {a_role} cannot manage {t_role}."
    return True, None


def set_user_internal(actor_id, actor_handle, target_user_id, is_internal, ip=None, ua=None):
    """Mark or unmark an account as internal/test respecting role hierarchy."""
    val = 1 if is_internal else 0
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        allowed, _ = _check_actor_can_manage(cursor, actor_id, target_user_id)
        if not allowed:
            return False
        cursor.execute("UPDATE users SET is_internal = ? WHERE user_id = ?", (val, target_user_id))
        ok = cursor.rowcount > 0
        conn.commit()
    finally:
        conn.close()
    if ok:
        log_admin_audit(actor_id, actor_handle, "user.mark_internal", "user", target_user_id, after={"is_internal": bool(val)}, ip=ip, user_agent=ua)
    return ok


def get_admin_audit_logs(actor="", action="", target="", date_from="", date_to="", limit=100):
    """Query append-only admin_audit_log with optional filters."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        sql = "SELECT * FROM admin_audit_log WHERE 1=1"
        params = []
        if actor:
            sql += " AND (LOWER(COALESCE(actor_user_id,'')) LIKE ? OR LOWER(COALESCE(actor_handle,'')) LIKE ?)"
            params.extend([f"%{actor.lower()}%", f"%{actor.lower()}%"])
        if action:
            sql += " AND LOWER(action) LIKE ?"
            params.append(f"%{action.lower()}%")
        if target:
            sql += " AND (LOWER(COALESCE(target_type,'')) LIKE ? OR LOWER(COALESCE(target_id,'')) LIKE ?)"
            params.extend([f"%{target.lower()}%", f"%{target.lower()}%"])
        if date_from:
            sql += " AND created_at >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND created_at <= ?"
            params.append(date_to + " 23:59:59")
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, min(500, int(limit or 100))))
        cursor.execute(sql, tuple(params))
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def set_user_plan(actor_id, actor_handle, target_user_id, plan_code, reason="", ip=None, ua=None):
    """Assign a plan to a user through the entitlements layer respecting role hierarchy."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        allowed, err = _check_actor_can_manage(cursor, actor_id, target_user_id)
        if not allowed:
            return False, err
        cursor.execute("SELECT code FROM plans WHERE code = ?", (plan_code,))
        if not cursor.fetchone():
            return False, "Plan not found."
        cursor.execute("UPDATE users SET plan_code = ? WHERE user_id = ?", (plan_code, target_user_id))
        conn.commit()
    finally:
        conn.close()
    log_admin_audit(actor_id, actor_handle, "plan.assign", "user", target_user_id, after={"plan_code": plan_code}, reason=reason, ip=ip, user_agent=ua)
    return True, "Plan updated."


def admin_list_users(search="", limit=50, offset=0, role="", status="", plan="", auth_type="", internal="", sort="created_desc"):
    """List users for Admin Console with filters, sorting, pagination, and security badges."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        where = " WHERE 1=1"
        params = []
        if search:
            q = f"%{search.strip().lower()}%"
            where += " AND (LOWER(COALESCE(u.handle,'')) LIKE ? OR LOWER(u.user_id) LIKE ? OR LOWER(COALESCE(u.email,'')) LIKE ? OR LOWER(COALESCE(u.display_name,'')) LIKE ?)"
            params.extend([q, q, q, q])
        if role in ("owner", "admin", "user"):
            where += " AND LOWER(COALESCE(u.role, 'user')) = ?"
            params.append(role)
        if status == "suspended":
            where += " AND COALESCE(u.is_suspended, 0) = 1"
        elif status == "active":
            where += " AND COALESCE(u.is_suspended, 0) = 0"
        elif status == "reset_required":
            where += " AND COALESCE(u.must_reset_password, 0) = 1"
        if plan:
            where += " AND COALESCE(u.plan_code, 'free') = ?"
            params.append(plan)
        if auth_type in ("guest", "google", "both"):
            where += " AND LOWER(COALESCE(u.auth_type, 'guest')) = ?"
            params.append(auth_type)
        if internal in ("1", "true"):
            where += " AND COALESCE(u.is_internal, 0) = 1"
        elif internal in ("0", "false"):
            where += " AND COALESCE(u.is_internal, 0) = 0"

        order_map = {
            "created_desc": "u.created_at DESC",
            "created_asc": "u.created_at ASC",
            "login_desc": "COALESCE(u.last_login_at, '') DESC",
            "attempts_desc": "attempts_count DESC",
            "handle_asc": "LOWER(COALESCE(u.handle, u.user_id)) ASC",
        }
        order_sql = order_map.get(sort, "u.created_at DESC")

        sql = f"""
            SELECT u.user_id, u.handle, u.display_name, u.email, u.auth_type, u.role,
                   COALESCE(u.is_internal, 0) AS is_internal,
                   COALESCE(u.is_suspended, 0) AS is_suspended,
                   COALESCE(u.must_reset_password, 0) AS must_reset_password,
                   COALESCE(u.totp_enabled, 0) AS totp_enabled,
                   CASE WHEN u.google_sub IS NOT NULL AND u.google_sub != '' THEN 1 ELSE 0 END AS google_linked,
                   COALESCE(u.plan_code, 'free') AS plan_code,
                   u.created_at, u.last_login_at,
                   (SELECT COUNT(*) FROM attempt_events ae WHERE ae.user_id = u.user_id) AS attempts_count,
                   (SELECT COUNT(*) FROM attempts att WHERE att.user_id = u.user_id) AS mocks_count,
                   (SELECT COUNT(*) FROM sessions s WHERE s.user_id = u.user_id AND s.expires_at > CURRENT_TIMESTAMP) AS sessions_count,
                   (SELECT MAX(ae.created_at) FROM attempt_events ae WHERE ae.user_id = u.user_id) AS last_activity_at,
                   (SELECT ae.mode FROM attempt_events ae WHERE ae.user_id = u.user_id ORDER BY ae.created_at DESC LIMIT 1) AS last_mode,
                   (SELECT m.set_name FROM attempt_events ae LEFT JOIN mcqs m ON m.id = ae.question_id WHERE ae.user_id = u.user_id ORDER BY ae.created_at DESC LIMIT 1) AS last_set
            FROM users u
            {where}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
        """
        q_params = list(params) + [max(1, min(200, int(limit or 50))), max(0, int(offset or 0))]
        cursor.execute(sql, tuple(q_params))
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def admin_count_users(search="", role="", status="", plan="", auth_type="", internal=""):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        where = " WHERE 1=1"
        params = []
        if search:
            q = f"%{search.strip().lower()}%"
            where += " AND (LOWER(COALESCE(u.handle,'')) LIKE ? OR LOWER(u.user_id) LIKE ? OR LOWER(COALESCE(u.email,'')) LIKE ? OR LOWER(COALESCE(u.display_name,'')) LIKE ?)"
            params.extend([q, q, q, q])
        if role in ("owner", "admin", "user"):
            where += " AND LOWER(COALESCE(u.role, 'user')) = ?"
            params.append(role)
        if status == "suspended":
            where += " AND COALESCE(u.is_suspended, 0) = 1"
        elif status == "active":
            where += " AND COALESCE(u.is_suspended, 0) = 0"
        elif status == "reset_required":
            where += " AND COALESCE(u.must_reset_password, 0) = 1"
        if plan:
            where += " AND COALESCE(u.plan_code, 'free') = ?"
            params.append(plan)
        if auth_type in ("guest", "google", "both"):
            where += " AND LOWER(COALESCE(u.auth_type, 'guest')) = ?"
            params.append(auth_type)
        if internal in ("1", "true"):
            where += " AND COALESCE(u.is_internal, 0) = 1"
        elif internal in ("0", "false"):
            where += " AND COALESCE(u.is_internal, 0) = 0"
        cursor.execute(f"SELECT COUNT(*) AS c FROM users u {where}", tuple(params))
        row = cursor.fetchone()
        return int(dict(row)["c"]) if row else 0
    finally:
        conn.close()


def admin_suspend_user(actor_id, actor_handle, target_user_id, suspend=True, reason="", ip=None, ua=None):
    """Suspend or reactivate a user enforcing strict role hierarchy."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        allowed, err = _check_actor_can_manage(cursor, actor_id, target_user_id)
        if not allowed:
            return False, err
        cursor.execute("UPDATE users SET is_suspended = ? WHERE user_id = ?", (1 if suspend else 0, target_user_id))
        if suspend:
            cursor.execute("DELETE FROM sessions WHERE user_id = ?", (target_user_id,))
        conn.commit()
    finally:
        conn.close()
    log_admin_audit(actor_id, actor_handle, "user.suspend" if suspend else "user.reactivate", "user", target_user_id, reason=reason, ip=ip, user_agent=ua)
    return True, "User updated."


def admin_force_logout(actor_id, actor_handle, target_user_id, ip=None, ua=None):
    """Revoke all sessions for target_user_id enforcing strict role hierarchy."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        allowed, err = _check_actor_can_manage(cursor, actor_id, target_user_id)
        if not allowed:
            return -1, err
        cursor.execute("DELETE FROM sessions WHERE user_id = ?", (target_user_id,))
        cnt = cursor.rowcount
        conn.commit()
    finally:
        conn.close()
    log_admin_audit(actor_id, actor_handle, "user.force_logout", "user", target_user_id, after={"revoked_sessions": cnt}, ip=ip, user_agent=ua)
    return cnt, None


def admin_revoke_session(actor_id, actor_handle, session_id, target_user_id, ip=None, ua=None):
    """Revoke a single session belonging to target_user_id enforcing role hierarchy."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        allowed, err = _check_actor_can_manage(cursor, actor_id, target_user_id)
        if not allowed:
            return False, err
        cursor.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (int(session_id), target_user_id))
        ok = cursor.rowcount > 0
        conn.commit()
    finally:
        conn.close()
    if ok:
        log_admin_audit(actor_id, actor_handle, "session.revoke", "session", session_id, after={"target_user_id": target_user_id}, ip=ip, user_agent=ua)
    return ok, None if ok else "Session not found."


def admin_force_password_reset(actor_id, actor_handle, target_user_id, ip=None, ua=None):
    """Invalidate sessions and set must_reset_password=1 enforcing strict role hierarchy."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        allowed, err = _check_actor_can_manage(cursor, actor_id, target_user_id)
        if not allowed:
            return False, err
        cursor.execute("UPDATE users SET must_reset_password = 1 WHERE user_id = ?", (target_user_id,))
        cursor.execute("DELETE FROM sessions WHERE user_id = ?", (target_user_id,))
        conn.commit()
    finally:
        conn.close()
    log_admin_audit(actor_id, actor_handle, "user.force_password_reset", "user", target_user_id, ip=ip, user_agent=ua)
    return True, None


def record_backup_metadata(actor_handle, redacted, size_bytes):
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    entry = {"at": now_iso, "by": actor_handle, "redacted": bool(redacted), "size_bytes": int(size_bytes)}
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT flag_value FROM system_flags WHERE flag_key = 'backup_history_json'")
        row = cursor.fetchone()
        hist = json.loads(dict(row)["flag_value"] or "[]") if row else []
        hist = ([entry] + hist)[:20]
        for k, v in (("last_backup_at", now_iso), ("backup_history_json", json.dumps(hist))):
            cursor.execute("""
                INSERT INTO system_flags (flag_key, flag_value, updated_by, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT (flag_key) DO UPDATE SET flag_value = excluded.flag_value, updated_by = excluded.updated_by, updated_at = CURRENT_TIMESTAMP
            """, (k, v, actor_handle))
        conn.commit()
    finally:
        conn.close()


def get_backup_status():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT flag_key, flag_value FROM system_flags WHERE flag_key IN ('last_backup_at', 'backup_history_json')")
        rows = {dict(r)["flag_key"]: dict(r)["flag_value"] for r in cursor.fetchall()}
        last_at = rows.get("last_backup_at") or ""
        hist = json.loads(rows.get("backup_history_json") or "[]")
        age_hours = None
        if last_at:
            try:
                dt = datetime.fromisoformat(last_at.replace("Z", "+00:00"))
                age_hours = round((datetime.now(timezone.utc) - dt).total_seconds() / 3600.0, 1)
            except ValueError:
                age_hours = None
        return {"last_backup_at": last_at or None, "age_hours": age_hours, "history": hist}
    finally:
        conn.close()


def admin_get_security_overview():
    """Return active admin sessions, 2FA posture, recent failed logins, and locked rate-limit keys."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.id, s.user_id, u.handle, u.role, COALESCE(u.totp_enabled, 0) AS totp_enabled,
                   s.ip_address, s.user_agent, s.created_at, s.last_seen_at, s.expires_at
            FROM sessions s JOIN users u ON u.user_id = s.user_id
            WHERE LOWER(COALESCE(u.role,'user')) IN ('owner','admin') AND s.expires_at > CURRENT_TIMESTAMP
            ORDER BY s.last_seen_at DESC LIMIT 50
        """)
        admin_sessions = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT user_id, handle, role, COALESCE(totp_enabled, 0) AS totp_enabled FROM users WHERE LOWER(COALESCE(role,'user')) IN ('owner','admin')")
        admins_2fa = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT id, user_id, event_type, ip_address, created_at FROM auth_audit_logs WHERE event_type LIKE '%fail%' ORDER BY id DESC LIMIT 25")
        failed_logins = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT key, fail_count AS attempts, locked_until FROM login_attempts WHERE fail_count > 0 OR locked_until IS NOT NULL ORDER BY fail_count DESC LIMIT 25")
        locked_keys = [dict(r) for r in cursor.fetchall()]
        return {
            "admin_sessions": admin_sessions,
            "admins_2fa": admins_2fa,
            "failed_logins": failed_logins,
            "locked_keys": locked_keys,
        }
    finally:
        conn.close()


def admin_get_funnel_analytics():
    """Return aggregate signup -> first attempt -> first mock -> 7d return funnel (excluding internal users)."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS c FROM users WHERE COALESCE(is_internal, 0) = 0")
        total_users = int(cursor.fetchone()["c"])
        cursor.execute("""
            SELECT COUNT(DISTINCT ae.user_id) AS c
            FROM attempt_events ae JOIN users u ON u.user_id = ae.user_id
            WHERE COALESCE(u.is_internal, 0) = 0
        """)
        first_attempt = int(cursor.fetchone()["c"])
        cursor.execute("""
            SELECT COUNT(DISTINCT a.user_id) AS c
            FROM attempts a JOIN users u ON u.user_id = a.user_id
            WHERE COALESCE(u.is_internal, 0) = 0
        """)
        first_mock = int(cursor.fetchone()["c"])
        return {
            "signups": total_users,
            "first_attempt_users": first_attempt,
            "first_mock_users": first_mock,
        }
    finally:
        conn.close()


def admin_env_checklist():
    """Return boolean status (never values) of required environment variables."""
    keys = [
        "DATABASE_URL", "DIRECT_DATABASE_URL", "GOOGLE_CLIENT_ID",
        "ADMIN_EMAILS", "ADMIN_BOOTSTRAP_TOKEN", "SITE_URL",
    ]
    return {k: bool(os.environ.get(k, "").strip()) for k in keys}


def get_system_flags():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT flag_key, flag_value, updated_at FROM system_flags")
        return {r["flag_key"]: r["flag_value"] for r in cursor.fetchall()}
    finally:
        conn.close()


def set_system_flag(actor_id, actor_handle, key, value, ip=None, ua=None):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO system_flags (flag_key, flag_value, updated_by, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT (flag_key) DO UPDATE SET flag_value = excluded.flag_value, updated_by = excluded.updated_by, updated_at = CURRENT_TIMESTAMP
        """, (key, str(value), actor_id))
        conn.commit()
    finally:
        conn.close()
    log_admin_audit(actor_id, actor_handle, "system.flag_update", "flag", key, after={"value": str(value)}, ip=ip, user_agent=ua)
    return True


def admin_search_mcqs(set_name=None, search="", limit=40):
    """Search MCQs across all 8 papers for Admin Console inline editor."""
    valid_sets = ("A", "B", "FR", "AFM", "AUDIT", "DT", "IDT", "IBS")
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        sql = """
            SELECT id, set_name, chapter_code, topic, question, option_a, option_b, option_c, option_d,
                   correct_option, explanation, section_ref, exam_tip,
                   COALESCE(visibility, 'global') AS visibility,
                   COALESCE(review_status, 'needs_review') AS review_status
            FROM mcqs
            WHERE 1=1
        """
        params = []
        if set_name and str(set_name).strip().upper() in valid_sets:
            sql += " AND set_name = ?"
            params.append(str(set_name).strip().upper())
        if search:
            raw = search.strip()
            q = f"%{raw.lower()}%"
            if raw.isdigit():
                sql += " AND (id = ? OR LOWER(question) LIKE ? OR LOWER(COALESCE(topic,'')) LIKE ? OR LOWER(chapter_code) LIKE ?)"
                params.extend([int(raw), q, q, q])
            else:
                sql += " AND (LOWER(question) LIKE ? OR LOWER(COALESCE(topic,'')) LIKE ? OR LOWER(chapter_code) LIKE ?)"
                params.extend([q, q, q])
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, min(100, int(limit or 40))))
        cursor.execute(sql, tuple(params))
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def admin_get_mcq(mcq_id):
    """Return full MCQ details, content-audit breakdown, available chapters, and version history."""
    from app.domain.content_audit import audit_mcq
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM mcqs WHERE id = ?", (int(mcq_id),))
        row = cursor.fetchone()
        if not row:
            return None
        mcq = dict(row)
        audit = audit_mcq(mcq)
        cursor.execute(
            "SELECT code, name, section_group, subject_id FROM chapters WHERE set_name = ? ORDER BY order_seq ASC, code ASC",
            (mcq.get("set_name") or "A",),
        )
        chapters = [dict(r) for r in cursor.fetchall()]
        cursor.execute(
            "SELECT id, edited_by_user_id, reason, created_at FROM mcq_versions WHERE mcq_id = ? ORDER BY id DESC LIMIT 10",
            (int(mcq_id),),
        )
        versions = [dict(r) for r in cursor.fetchall()]
        cursor.execute(
            """
            SELECT qr.id, qr.reason, qr.details, qr.status, qr.created_at, u.handle
            FROM question_reports qr
            LEFT JOIN users u ON qr.user_id = u.user_id
            WHERE qr.mcq_id = ? AND qr.status = 'open'
            ORDER BY qr.created_at DESC
            """,
            (int(mcq_id),),
        )
        open_reports = [dict(r) for r in cursor.fetchall()]
        return {"mcq": mcq, "audit": audit, "chapters": chapters, "versions": versions, "open_reports": open_reports}
    finally:
        conn.close()


def admin_update_mcq(actor_id, actor_handle, mcq_id, fields, ip=None, ua=None):
    """Update editable MCQ fields from Admin Console with chapter/subject sync, answer-key versioning & audit."""
    allowed = (
        "set_name", "chapter_code", "topic", "question",
        "option_a", "option_b", "option_c", "option_d",
        "correct_option", "explanation",
        "why_incorrect_a", "why_incorrect_b", "why_incorrect_c", "why_incorrect_d",
        "section_ref", "source_url_or_ref", "source_tag", "exam_tip",
        "difficulty", "visibility", "case_scenario",
    )
    updates = {}
    for k in allowed:
        if k in fields and fields[k] is not None:
            val = str(fields[k]).strip()
            if k in ("set_name", "correct_option"):
                val = val.upper()
            updates[k] = val
    if "marks" in fields and fields["marks"] not in (None, ""):
        try:
            mv = int(fields["marks"])
            if mv < 1 or mv > 20:
                return False, "marks must be between 1 and 20."
            updates["marks"] = mv
        except (TypeError, ValueError):
            return False, "Invalid marks value."
    if "is_case_study" in fields and fields["is_case_study"] is not None:
        updates["is_case_study"] = 1 if fields["is_case_study"] in (True, 1, "1", "true") else 0
    if "correct_option" in updates and updates["correct_option"] not in ("A", "B", "C", "D"):
        return False, "correct_option must be A, B, C, or D."
    if "set_name" in updates and updates["set_name"] not in ("A", "B", "FR", "AFM", "AUDIT", "DT", "IDT", "IBS"):
        return False, "Invalid set_name."
    if "visibility" in updates and updates["visibility"] not in ("global", "pending_review", "hidden"):
        return False, "visibility must be global, pending_review, or hidden."
    if "case_scenario" in updates and "is_case_study" not in updates:
        updates["is_case_study"] = 1 if updates["case_scenario"] else 0
    if not updates:
        return False, "No fields to update."

    reason = str(fields.get("reason") or "").strip()
    source_ref = str(fields.get("source_ref") or fields.get("source_url_or_ref") or fields.get("section_ref") or "").strip()

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM mcqs WHERE id = ?", (int(mcq_id),))
        old_row = cursor.fetchone()
        if not old_row:
            return False, "MCQ not found."
        old_d = dict(old_row)

        # Keep subject_id and chapter_id strictly in sync when paper or chapter_code changes
        eff_set = updates.get("set_name") or old_d.get("set_name") or "A"
        eff_ch = updates.get("chapter_code") if "chapter_code" in updates else (old_d.get("chapter_code") or "")
        if "set_name" in updates or "chapter_code" in updates:
            sub_code = "SCPM_SPOM" if eff_set == "B" else ("LAW_SPOM" if eff_set == "A" else eff_set)
            cursor.execute("SELECT id FROM subjects WHERE UPPER(code) = ?", (sub_code,))
            sr = cursor.fetchone()
            if sr:
                updates["subject_id"] = int(dict(sr)["id"])
            if eff_ch:
                cursor.execute("SELECT id, section_group FROM chapters WHERE set_name = ? AND code = ?", (eff_set, eff_ch))
                cr = cursor.fetchone()
                if cr:
                    cd = dict(cr)
                    updates["chapter_id"] = int(cd["id"])
                    if cd.get("section_group"):
                        updates["section_group"] = cd["section_group"]

        key_changed = "correct_option" in updates and updates["correct_option"] != (old_d.get("correct_option") or "").upper()
        if key_changed:
            if len(reason) < 10:
                return False, "Changing correct_option requires a reason of at least 10 characters."
            if not source_ref:
                return False, "Changing correct_option requires a source or section reference."
            cursor.execute("""
                INSERT INTO mcq_versions (mcq_id, edited_by_user_id, reason, snapshot_json)
                VALUES (?, ?, ?, ?)
            """, (
                int(mcq_id),
                actor_id,
                f"{reason} [source: {source_ref}]",
                json.dumps({**old_d, "new_correct_option": updates["correct_option"], "source_ref": source_ref}, default=str),
            ))

        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        params = list(updates.values()) + [int(mcq_id)]
        cursor.execute(f"UPDATE mcqs SET {set_clause} WHERE id = ?", tuple(params))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log_admin_audit(actor_id, actor_handle, "content.mcq_key_change" if key_changed else "content.mcq_edit", "mcq", mcq_id,
                    before={"correct_option": old_d.get("correct_option"), "visibility": old_d.get("visibility"), "chapter_code": old_d.get("chapter_code")},
                    after=updates, reason=reason, ip=ip, user_agent=ua)
    return True, "MCQ updated."


def admin_delete_mcq(actor_id, actor_handle, mcq_id, reason="", ip=None, ua=None):
    """Delete an MCQ from Admin Console after snapshotting full record to mcq_versions & auditing."""
    reason_clean = str(reason or "").strip()
    if len(reason_clean) < 5:
        return False, "Deletion reason must be at least 5 characters."
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM mcqs WHERE id = ?", (int(mcq_id),))
        old_row = cursor.fetchone()
        if not old_row:
            return False, "MCQ not found."
        old_d = dict(old_row)
        cursor.execute(
            """
            INSERT INTO mcq_versions (mcq_id, edited_by_user_id, reason, snapshot_json)
            VALUES (?, ?, ?, ?)
            """,
            (int(mcq_id), actor_id, f"DELETED: {reason_clean}", json.dumps(old_d, default=str)),
        )
        cursor.execute("DELETE FROM question_reports WHERE mcq_id = ?", (int(mcq_id),))
        cursor.execute("DELETE FROM bookmarks WHERE mcq_id = ?", (int(mcq_id),))
        cursor.execute("DELETE FROM mistakes_book WHERE mcq_id = ?", (int(mcq_id),))
        cursor.execute("DELETE FROM question_progress WHERE mcq_id = ?", (int(mcq_id),))
        cursor.execute("DELETE FROM attempt_events WHERE question_id = ?", (int(mcq_id),))
        cursor.execute("DELETE FROM question_state WHERE question_id = ?", (int(mcq_id),))
        cursor.execute("DELETE FROM mcqs WHERE id = ?", (int(mcq_id),))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log_admin_audit(
        actor_id, actor_handle, "content.mcq_delete", "mcq", mcq_id,
        before={"set_name": old_d.get("set_name"), "chapter_code": old_d.get("chapter_code"), "question": (old_d.get("question") or "")[:160]},
        after={"deleted": True},
        reason=reason_clean, ip=ip, user_agent=ua,
    )
    return True, f"MCQ #{mcq_id} deleted."


def admin_get_user_detail(target_user_id):
    """Return user profile, linked identities, active sessions, recent attempts, and audit trail."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (target_user_id,))
        u = cursor.fetchone()
        if not u:
            return None
        profile = _format_user_row(u)
        cursor.execute("SELECT provider, email, email_verified, is_primary, linked_at, last_used_at FROM identities WHERE user_id = ?", (target_user_id,))
        identities = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT id, ip_address, user_agent, created_at, expires_at FROM sessions WHERE user_id = ? ORDER BY created_at DESC LIMIT 10", (target_user_id,))
        sessions = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT id, set_name, mode, score, max_marks, percentage, passed, attempted_at FROM attempts WHERE user_id = ? ORDER BY id DESC LIMIT 10", (target_user_id,))
        attempts = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT id, actor_handle, action, reason, created_at FROM admin_audit_log WHERE target_type = 'user' AND target_id = ? ORDER BY id DESC LIMIT 10", (target_user_id,))
        audits = [dict(r) for r in cursor.fetchall()]
        cursor.execute(
            """
            SELECT ae.question_id, COALESCE(m.set_name, 'A') AS set_name, ae.mode, ae.is_correct,
                   ae.confidence, ae.time_taken_sec AS time_spent_sec, ae.created_at
            FROM attempt_events ae
            LEFT JOIN mcqs m ON m.id = ae.question_id
            WHERE ae.user_id = ?
            ORDER BY ae.created_at DESC LIMIT 12
            """,
            (target_user_id,),
        )
        recent_events = [dict(r) for r in cursor.fetchall()]
        active_practice = None
        try:
            cursor.execute(
                "SELECT set_name, mode, current_index, elapsed_seconds, updated_at FROM practice_sessions WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1",
                (target_user_id,),
            )
            ap = cursor.fetchone()
            active_practice = dict(ap) if ap else None
        except Exception:
            active_practice = None
        cursor.execute(
            "SELECT preferred_subject_id, preferred_set, target_attempt, daily_goal, exam_date FROM user_preferences WHERE user_id = ?",
            (target_user_id,),
        )
        pref_row = cursor.fetchone()
        return {
            "profile": profile,
            "identities": identities,
            "sessions": sessions,
            "attempts": attempts,
            "audits": audits,
            "recent_events": recent_events,
            "active_practice": active_practice,
            "preferences": dict(pref_row) if pref_row else {},
        }
    finally:
        conn.close()


# Sibling repository imports bound post-definition to keep module DAG cycle-free
from app.db.auth_repo import (
    _format_user_row,
)
