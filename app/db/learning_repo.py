"""Attempts (single source of truth), practice/mock engines, mistakes, bookmarks, notes, and dashboards."""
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

def toggle_bookmark(mcq_id, notes="", user_id='default'):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()
        cursor.execute("SELECT id FROM bookmarks WHERE mcq_id = ? AND user_id = ?", (mcq_id, user_id))
        existing = cursor.fetchone()
        if existing:
            cursor.execute("DELETE FROM bookmarks WHERE mcq_id = ? AND user_id = ?", (mcq_id, user_id))
            is_bookmarked = False
        else:
            cursor.execute("INSERT INTO bookmarks (user_id, mcq_id, notes) VALUES (?, ?, ?)", (user_id, mcq_id, notes))
            is_bookmarked = True
        conn.commit()
        return is_bookmarked
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_bookmarked_mcqs(user_id='default'):
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = (user_id or 'default').strip()
    cursor.execute("""
        SELECT m.*, 1 as is_bookmarked, b.created_at as bookmarked_at, b.notes as bookmark_notes
        FROM bookmarks b
        JOIN mcqs m ON b.mcq_id = m.id
        WHERE b.user_id = ?
        ORDER BY b.created_at DESC
    """, (user_id,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def record_mistake(mcq_id, selected_option, user_id='default'):
    """Called automatically upon test evaluation when answer is wrong"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()

        cursor.execute("SELECT set_name, chapter_code FROM mcqs WHERE id = ?", (mcq_id,))
        row = cursor.fetchone()
        if not row:
            return

        set_name = row['set_name']
        chapter_code = row['chapter_code']

        cursor.execute("""
        INSERT INTO mistakes_book (user_id, mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status)
        VALUES (?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP, 'Unrevised')
        ON CONFLICT(user_id, mcq_id) DO UPDATE SET
            incorrect_count = mistakes_book.incorrect_count + 1,
            last_selected_option = excluded.last_selected_option,
            last_attempted_at = CURRENT_TIMESTAMP,
            revision_status = CASE WHEN mistakes_book.revision_status = 'Mastered' THEN 'Reviewed' ELSE mistakes_book.revision_status END
        """, (user_id, mcq_id, set_name, chapter_code, selected_option))

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_correct_attempt(mcq_id, user_id='default'):
    """If user previously failed and now gets it right, upgrade status"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()
        cursor.execute("SELECT revision_status FROM mistakes_book WHERE mcq_id = ? AND user_id = ?", (mcq_id, user_id))
        row = cursor.fetchone()
        if row:
            new_status = 'Mastered' if row['revision_status'] == 'Reviewed' else 'Reviewed'
            cursor.execute("UPDATE mistakes_book SET revision_status = ?, last_attempted_at = CURRENT_TIMESTAMP WHERE mcq_id = ? AND user_id = ?", (new_status, mcq_id, user_id))
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_mistakes_book(set_name=None, status=None, user_id='default', limit=None, offset=0):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()
        query = """
            SELECT mb.*, m.question, m.option_a, m.option_b, m.option_c, m.option_d,
                   m.correct_option, m.explanation, m.section_ref, m.exam_tip, m.topic,
                   m.source_tag, m.difficulty, c.name as chapter_name
            FROM mistakes_book mb
            JOIN mcqs m ON mb.mcq_id = m.id
            LEFT JOIN chapters c ON mb.chapter_code = c.code AND mb.set_name = c.set_name
            WHERE mb.user_id = ?
        """
        params = [user_id]
        if set_name and set_name != 'all':
            query += " AND mb.set_name = ?"
            params.append(set_name.upper())
        if status and status != 'all':
            query += " AND mb.revision_status = ?"
            params.append(status)

        query += " ORDER BY mb.incorrect_count DESC, mb.last_attempted_at DESC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params.extend([int(limit), int(offset or 0)])
        cursor.execute(query, params)
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def update_mistake_status(mistake_id, status, notes=None, user_id='default'):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()
        if notes is not None:
            cursor.execute("UPDATE mistakes_book SET revision_status = ?, notes = ? WHERE id = ? AND user_id = ?", (status, notes, mistake_id, user_id))
        else:
            cursor.execute("UPDATE mistakes_book SET revision_status = ? WHERE id = ? AND user_id = ?", (status, mistake_id, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def save_attempt(data, user_id='default', client_event_id=None):
    """Atomically save a mock/practice attempt and batch-update mistakes_book & question_progress in 1 transaction."""
    conn = get_db_connection()
    user_id = (user_id or 'default').strip()
    total_q = int(data.get('total_questions', 0))
    attempted = int(data.get('attempted', 0))
    correct = int(data.get('correct', 0))
    incorrect = int(data.get('incorrect', 0))
    score = float(data.get('score', 0.0))
    max_marks = float(data.get('max_marks', 100.0))
    percentage = (score / max_marks * 100) if max_marks > 0 else 0.0
    passed = 1 if percentage >= 50.0 else 0
    evt_id = (client_event_id or data.get('client_event_id') or '').strip() or None

    try:
        cursor = conn.cursor()
        if evt_id:
            cursor.execute("SELECT id FROM attempts WHERE user_id = ? AND client_event_id = ?", (user_id, evt_id))
            dup = cursor.fetchone()
            if dup:
                return {
                    "id": dup[0],
                    "score": score,
                    "max_marks": max_marks,
                    "percentage": round(percentage, 2),
                    "passed": bool(passed),
                    "attempted": attempted,
                    "correct": correct,
                    "incorrect": incorrect,
                    "deduplicated": True,
                }

        cursor.execute("""
            INSERT INTO attempts (
                user_id, set_name, mode, chapter_code, total_questions, attempted,
                correct, incorrect, score, max_marks, percentage, passed,
                time_taken_seconds, breakdown_json, responses_json, client_event_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            data.get('set_name', 'A').upper(),
            data.get('mode', 'full_mock_50'),
            data.get('chapter_code', None),
            total_q,
            attempted,
            correct,
            incorrect,
            score,
            max_marks,
            percentage,
            passed,
            int(data.get('time_taken_seconds', 0)),
            json.dumps(data.get('breakdown', {})),
            json.dumps(data.get('responses', [])),
            evt_id,
        ))
        attempt_id = cursor.lastrowid

        responses = [r for r in data.get('responses', []) if r.get('id') and (r.get('is_attempted') or r.get('is_correct'))]
        if responses:
            q_ids = list({int(r['id']) for r in responses})
            placeholders = ",".join("?" for _ in q_ids)
            cursor.execute(f"SELECT id, set_name, chapter_code FROM mcqs WHERE id IN ({placeholders})", q_ids)
            mcq_meta = {int(r['id']): (r['set_name'], r['chapter_code']) for r in cursor.fetchall()}

            wrong_params = []
            correct_q_ids = []
            qprog_params = []
            for resp in responses:
                qid = int(resp['id'])
                meta = mcq_meta.get(qid)
                if not meta:
                    continue
                s_name, ch_code = meta
                is_corr = bool(resp.get('is_correct'))
                if resp.get('is_attempted') and not is_corr:
                    wrong_params.append((user_id, qid, s_name, ch_code, resp.get('selected_option')))
                elif is_corr:
                    correct_q_ids.append(qid)

                last_res = 'correct' if is_corr else 'incorrect'
                cor_inc = 1 if is_corr else 0
                inc_inc = 0 if is_corr else 1
                qprog_params.append((user_id, qid, s_name, ch_code, cor_inc, inc_inc, last_res, cor_inc, inc_inc))

            if wrong_params:
                cursor.executemany("""
                    INSERT INTO mistakes_book (user_id, mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status)
                    VALUES (?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP, 'Unrevised')
                    ON CONFLICT(user_id, mcq_id) DO UPDATE SET
                        incorrect_count = mistakes_book.incorrect_count + 1,
                        last_selected_option = excluded.last_selected_option,
                        last_attempted_at = CURRENT_TIMESTAMP,
                        revision_status = CASE WHEN mistakes_book.revision_status = 'Mastered' THEN 'Reviewed' ELSE mistakes_book.revision_status END
                """, wrong_params)

            if correct_q_ids:
                ph_c = ",".join("?" for _ in correct_q_ids)
                cursor.execute(f"""
                    UPDATE mistakes_book
                    SET revision_status = CASE WHEN revision_status = 'Reviewed' THEN 'Mastered' ELSE 'Reviewed' END,
                        last_attempted_at = CURRENT_TIMESTAMP
                    WHERE user_id = ? AND mcq_id IN ({ph_c})
                """, [user_id] + correct_q_ids)

            if qprog_params:
                cursor.executemany("""
                    INSERT INTO question_progress (user_id, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at)
                    VALUES (?, ?, ?, ?, 1, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(user_id, mcq_id) DO UPDATE SET
                        attempt_count = question_progress.attempt_count + 1,
                        correct_count = question_progress.correct_count + ?,
                        incorrect_count = question_progress.incorrect_count + ?,
                        last_result = excluded.last_result,
                        last_attempted_at = CURRENT_TIMESTAMP
                """, qprog_params)

            for idx_r, resp in enumerate(responses):
                qid = int(resp['id'])
                if qid not in mcq_meta:
                    continue
                _upsert_question_state_and_daily(
                    cursor,
                    user_id=user_id,
                    question_id=qid,
                    mode=data.get('mode', 'mock'),
                    selected_option=resp.get('selected_option'),
                    is_correct=bool(resp.get('is_correct')),
                    time_taken_sec=int(resp.get('time_taken_sec', 0)),
                    confidence=resp.get('confidence'),
                    session_id=str(attempt_id),
                    client_event_id=f"{evt_id}_{idx_r}" if evt_id else None,
                    is_mock_submit=(idx_r == 0)
                )

        conn.commit()
        return {
            "id": attempt_id,
            "score": score,
            "max_marks": max_marks,
            "percentage": round(percentage, 2),
            "passed": bool(passed),
            "attempted": attempted,
            "correct": correct,
            "incorrect": incorrect
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_attempts(limit=25, user_id='default', offset=0):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()
        cursor.execute("SELECT * FROM attempts WHERE user_id = ? ORDER BY attempted_at DESC LIMIT ? OFFSET ?", (user_id, int(limit), int(offset or 0)))
        rows = []
        for r in cursor.fetchall():
            d = dict(r)
            d['breakdown'] = json.loads(d['breakdown_json']) if d['breakdown_json'] else {}
            d['responses'] = json.loads(d['responses_json']) if d['responses_json'] else []
            rows.append(d)
        return rows
    finally:
        conn.close()


def get_stats(user_id='default'):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()

        cursor.execute("""
            SELECT
                SUM(CASE WHEN set_name = 'A' THEN 1 ELSE 0 END) AS count_a,
                SUM(CASE WHEN set_name = 'B' THEN 1 ELSE 0 END) AS count_b,
                SUM(CASE WHEN source_tag = 'Offline SPOM Recall' THEN 1 ELSE 0 END) AS count_recall,
                SUM(CASE WHEN source_tag = 'ICAI BoS Module' THEN 1 ELSE 0 END) AS count_icai
            FROM mcqs
        """)
        m_row = cursor.fetchone()
        count_a = int((m_row['count_a'] or 0) if m_row else 0)
        count_b = int((m_row['count_b'] or 0) if m_row else 0)
        count_recall = int((m_row['count_recall'] or 0) if m_row else 0)
        count_icai = int((m_row['count_icai'] or 0) if m_row else 0)

        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM bookmarks WHERE user_id = ?) AS b_cnt,
                (SELECT COUNT(*) FROM mistakes_book WHERE revision_status != 'Mastered' AND user_id = ?) AS m_cnt,
                (SELECT COUNT(*) FROM topics WHERE priority_level IN ('Very High Priority', 'High Priority')) AS t_cnt
        """, (user_id, user_id))
        u_row = cursor.fetchone()
        count_bookmarks = int(u_row['b_cnt'] or 0)
        count_active_mistakes = int(u_row['m_cnt'] or 0)
        count_high_priority_topics = int(u_row['t_cnt'] or 0)

        cursor.execute("""
            SELECT
                COUNT(*) AS total_attempts,
                SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) AS passed_attempts,
                AVG(percentage) AS avg_score
            FROM attempts
            WHERE user_id = ?
        """, (user_id,))
        a_row = cursor.fetchone()
        total_attempts = int((a_row['total_attempts'] or 0) if a_row else 0)
        passed_attempts = int((a_row['passed_attempts'] or 0) if a_row else 0)
        avg_score = round(float(a_row['avg_score']), 1) if (a_row and a_row['avg_score'] is not None) else 0.0

        return {
            "count_set_a": count_a,
            "count_set_b": count_b,
            "total_mcqs": count_a + count_b,
            "offline_recalls": count_recall,
            "icai_official": count_icai,
            "bookmarks_count": count_bookmarks,
            "active_mistakes_count": count_active_mistakes,
            "high_priority_topics": count_high_priority_topics,
            "total_attempts": total_attempts,
            "passed_attempts": passed_attempts,
            "pass_rate": round((passed_attempts / total_attempts * 100), 1) if total_attempts > 0 else 0.0,
            "avg_score": avg_score
        }
    finally:
        conn.close()


def record_question_progress(mcq_id, is_correct, user_id='default'):
    """Update question attempt metrics upon practice drill or mock test attempt"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_id = (user_id or 'default').strip()
        cursor.execute("SELECT set_name, chapter_code FROM mcqs WHERE id = ?", (mcq_id,))
        q_row = cursor.fetchone()
        if not q_row:
            return

        set_name = q_row['set_name']
        chapter_code = q_row['chapter_code']
        last_res = 'correct' if is_correct else 'incorrect'
        inc_inc = 0 if is_correct else 1
        cor_inc = 1 if is_correct else 0

        cursor.execute("""
        INSERT INTO question_progress (user_id, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at)
        VALUES (?, ?, ?, ?, 1, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, mcq_id) DO UPDATE SET
            attempt_count = question_progress.attempt_count + 1,
            correct_count = question_progress.correct_count + ?,
            incorrect_count = question_progress.incorrect_count + ?,
            last_result = excluded.last_result,
            last_attempted_at = CURRENT_TIMESTAMP
        """, (user_id, mcq_id, set_name, chapter_code, cor_inc, inc_inc, last_res, cor_inc, inc_inc))

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_practice_attempt_atomic(user_id, mcq_id, is_correct, selected_text='', client_event_id=None, confidence=None, time_spent_sec=0, conn=None, mcq_row=None):
    """Record a single practice drill attempt + mistake/mastery (3-streak auto-promote, 1/3/7/21d SR) + question_progress in 1 transaction."""
    user_id = (user_id or 'default').strip()
    evt_id = (client_event_id or '').strip() or None
    conf = confidence if confidence in ('Sure', 'Unsure', 'Guess') else None
    t_sec = max(0, int(time_spent_sec or 0))
    own_conn = conn is None
    if own_conn:
        conn = get_db_connection()
    try:
        cursor = conn.cursor()
        if evt_id:
            cursor.execute("SELECT 1 FROM practice_events WHERE user_id = ? AND client_event_id = ?", (user_id, evt_id))
            if cursor.fetchone():
                return {"deduplicated": True}

        if mcq_row is not None:
            mcq = mcq_row
        else:
            cursor.execute("SELECT id, set_name, chapter_code, option_a, option_b, option_c, option_d FROM mcqs WHERE id = ?", (mcq_id,))
            mcq = cursor.fetchone()
        if not mcq:
            return {"missing": True}

        set_name = mcq['set_name']
        chapter_code = mcq['chapter_code']

        if is_correct:
            cursor.execute("SELECT revision_status, COALESCE(consecutive_correct, 0) AS cc FROM mistakes_book WHERE mcq_id = ? AND user_id = ?", (mcq_id, user_id))
            m_row = cursor.fetchone()
            if m_row:
                new_cc = int(m_row['cc'] or 0) + 1
                new_status = 'Mastered' if new_cc >= 3 else 'Reviewed'
                intervals = [1, 3, 7, 21]
                days_ahead = intervals[min(new_cc - 1, len(intervals) - 1)]
                next_rev = (_utcnow() + timedelta(days=days_ahead)).strftime("%Y-%m-%d %H:%M:%S")
                cursor.execute(
                    "UPDATE mistakes_book SET revision_status = ?, consecutive_correct = ?, next_review_at = ?, last_attempted_at = CURRENT_TIMESTAMP WHERE mcq_id = ? AND user_id = ?",
                    (new_status, new_cc, next_rev, mcq_id, user_id)
                )
        else:
            orig_sel_key = 'A'
            for db_k in ['A', 'B', 'C', 'D']:
                if mcq[f'option_{db_k.lower()}'] == selected_text:
                    orig_sel_key = db_k
                    break
            next_rev = (_utcnow() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
            INSERT INTO mistakes_book (user_id, mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status, consecutive_correct, next_review_at)
            VALUES (?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP, 'Unrevised', 0, ?)
            ON CONFLICT(user_id, mcq_id) DO UPDATE SET
                incorrect_count = mistakes_book.incorrect_count + 1,
                last_selected_option = excluded.last_selected_option,
                last_attempted_at = CURRENT_TIMESTAMP,
                consecutive_correct = 0,
                next_review_at = excluded.next_review_at,
                revision_status = 'Unrevised'
            """, (user_id, mcq_id, set_name, chapter_code, orig_sel_key, next_rev))

        last_res = 'correct' if is_correct else 'incorrect'
        cor_inc = 1 if is_correct else 0
        inc_inc = 0 if is_correct else 1
        cursor.execute("""
        INSERT INTO question_progress (user_id, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at, consecutive_correct, last_confidence, last_time_sec)
        VALUES (?, ?, ?, ?, 1, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?)
        ON CONFLICT(user_id, mcq_id) DO UPDATE SET
            attempt_count = question_progress.attempt_count + 1,
            correct_count = question_progress.correct_count + ?,
            incorrect_count = question_progress.incorrect_count + ?,
            last_result = excluded.last_result,
            last_attempted_at = CURRENT_TIMESTAMP,
            consecutive_correct = CASE WHEN ? = 1 THEN COALESCE(question_progress.consecutive_correct, 0) + 1 ELSE 0 END,
            last_confidence = COALESCE(excluded.last_confidence, question_progress.last_confidence),
            last_time_sec = excluded.last_time_sec
        """, (user_id, mcq_id, set_name, chapter_code, cor_inc, inc_inc, last_res, cor_inc, conf, t_sec, cor_inc, inc_inc, cor_inc))

        if evt_id:
            cursor.execute(
                "INSERT INTO practice_events (user_id, client_event_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
                (user_id, evt_id)
            )

        orig_sel_key = None
        for db_k in ['A', 'B', 'C', 'D']:
            if mcq[f'option_{db_k.lower()}'] == selected_text:
                orig_sel_key = db_k
                break
        _upsert_question_state_and_daily(
            cursor,
            user_id=user_id,
            question_id=mcq_id,
            mode='practice',
            selected_option=orig_sel_key,
            is_correct=is_correct,
            time_taken_sec=t_sec,
            confidence=conf,
            client_event_id=evt_id
        )

        conn.commit()
        return {"deduplicated": False}
    except Exception:
        conn.rollback()
        raise
    finally:
        if own_conn:
            conn.close()


def get_bank_coverage(set_name='A', user_id='default'):
    """
    Returns high-yield coverage metrics in 1 single GROUP BY query.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        set_name = set_name.upper()
        user_id = (user_id or 'default').strip()

        cursor.execute("""
            SELECT
                c.code,
                c.name,
                c.section_group,
                COUNT(m.id) AS total_mcqs,
                COUNT(CASE WHEN COALESCE(qp.attempt_count, 0) > 0 THEN 1 END) AS attempted,
                COUNT(CASE WHEN qp.attempt_count IS NULL OR qp.attempt_count = 0 THEN 1 END) AS never_attempted,
                COUNT(CASE WHEN COALESCE(qp.attempt_count, 0) > 0 AND (
                    COALESCE(qp.last_result, '') = 'incorrect'
                    OR COALESCE(qp.incorrect_count, 0) > COALESCE(qp.correct_count, 0)
                    OR COALESCE(qp.correct_count, 0) = 0
                ) THEN 1 END) AS wrong_many_times,
                COUNT(CASE WHEN COALESCE(qp.attempt_count, 0) > 0 AND NOT (
                    COALESCE(qp.last_result, '') = 'incorrect'
                    OR COALESCE(qp.incorrect_count, 0) > COALESCE(qp.correct_count, 0)
                    OR COALESCE(qp.correct_count, 0) = 0
                ) THEN 1 END) AS correct_many_times
            FROM chapters c
            LEFT JOIN mcqs m ON c.code = m.chapter_code AND c.set_name = m.set_name
            LEFT JOIN question_progress qp ON m.id = qp.mcq_id AND qp.user_id = ?
            WHERE c.set_name = ?
            GROUP BY c.id
            ORDER BY c.order_seq ASC
        """, (user_id, set_name))
        chapters_breakdown = [dict(r) for r in cursor.fetchall()]

        total_mcqs = sum(int(ch['total_mcqs'] or 0) for ch in chapters_breakdown)
        attempted_count = sum(int(ch['attempted'] or 0) for ch in chapters_breakdown)
        never_attempted_count = sum(int(ch['never_attempted'] or 0) for ch in chapters_breakdown)
        wrong_many_times_count = sum(int(ch['wrong_many_times'] or 0) for ch in chapters_breakdown)
        correct_many_times_count = sum(int(ch['correct_many_times'] or 0) for ch in chapters_breakdown)
        coverage_pct = round((attempted_count / total_mcqs * 100), 1) if total_mcqs > 0 else 0.0

        return {
            "set_name": set_name,
            "user_id": user_id,
            "total_mcqs": total_mcqs,
            "attempted": attempted_count,
            "never_attempted": never_attempted_count,
            "wrong_many_times": wrong_many_times_count,
            "correct_many_times": correct_many_times_count,
            "coverage_pct": coverage_pct,
            "chapters": chapters_breakdown
        }
    finally:
        conn.close()


def get_cohort_mcqs(set_name='A', cohort='never_attempted', chapter_codes=None, limit=None, random_order=True, user_id='default'):
    """
    Fetch questions filtered by coverage cohort for specific user:
    - never_attempted: Questions not yet attempted by user
    - wrong_many_times: Questions with repeated errors or last answered incorrectly
    - correct_many_times: Questions answered correctly / mastered
    - attempted: All attempted questions
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    set_name = set_name.upper()
    user_id = (user_id or 'default').strip()

    query = """
        SELECT m.*,
               CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
               COALESCE(qp.attempt_count, 0) as user_attempt_count,
               COALESCE(qp.correct_count, 0) as user_correct_count,
               COALESCE(qp.incorrect_count, 0) as user_incorrect_count,
               COALESCE(qp.last_result, '') as user_last_result,
               CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
               mb.revision_status as mistake_status
        FROM mcqs m
        LEFT JOIN question_progress qp ON m.id = qp.mcq_id AND qp.user_id = ?
        LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
        LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
        WHERE m.set_name = ?
    """
    params = [user_id, user_id, user_id, set_name]

    if cohort == 'never_attempted':
        query += " AND (qp.attempt_count IS NULL OR qp.attempt_count = 0)"
    elif cohort == 'wrong_many_times':
        query += " AND COALESCE(qp.attempt_count, 0) > 0 AND (COALESCE(qp.last_result, '') = 'incorrect' OR COALESCE(qp.incorrect_count, 0) > COALESCE(qp.correct_count, 0) OR COALESCE(qp.correct_count, 0) = 0)"
    elif cohort == 'correct_many_times':
        query += " AND COALESCE(qp.attempt_count, 0) > 0 AND NOT (COALESCE(qp.last_result, '') = 'incorrect' OR COALESCE(qp.incorrect_count, 0) > COALESCE(qp.correct_count, 0) OR COALESCE(qp.correct_count, 0) = 0)"
    elif cohort == 'attempted':
        query += " AND COALESCE(qp.attempt_count, 0) > 0"

    if chapter_codes and chapter_codes != 'all':
        if isinstance(chapter_codes, (list, tuple)):
            codes = [c.strip() for c in chapter_codes if c.strip() and c.strip().lower() != 'all']
        elif isinstance(chapter_codes, str) and ',' in chapter_codes:
            codes = [c.strip() for c in chapter_codes.split(',') if c.strip() and c.strip().lower() != 'all']
        else:
            codes = [chapter_codes.strip()] if str(chapter_codes).strip().lower() != 'all' else []

        if len(codes) == 1:
            query += " AND m.chapter_code = ?"
            params.append(codes[0])
        elif len(codes) > 1:
            placeholders = ','.join(['?'] * len(codes))
            query += f" AND m.chapter_code IN ({placeholders})"
            params.extend(codes)

    if random_order:
        query += " ORDER BY RANDOM()"
    else:
        query += " ORDER BY m.id ASC"

    if limit and int(limit) > 0:
        query += f" LIMIT {int(limit)}"

    cursor.execute(query, params)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def get_practice_questions(
    set_name='A',
    mode='mixed',
    chapter_code=None,
    count=10,
    cohort=None,
    user_id='default',
    scope='subject',
    trap_category=None,
    question_type=None,
    cognitive_level=None,
    amendment_only=False,
):
    """
    Supports Practice Modes, Last-Mile Revision, Academic Filters & Cohort Coverage:
    - mode='last_mile': single-source-of-truth prioritiser (mistakes + guesses + traps + amendments)
    - Optional filters: trap_category, question_type, cognitive_level (1-5), amendment_only
    """
    user_id = (user_id or 'default').strip()
    has_acad_filter = bool(trap_category or question_type or cognitive_level or amendment_only)
    active_cohort = cohort or (mode if mode in ('never_attempted', 'wrong_many_times', 'correct_many_times', 'attempted') else None)
    if active_cohort and not has_acad_filter:
        return get_cohort_mcqs(set_name=set_name, cohort=active_cohort, chapter_codes=chapter_code, limit=count, random_order=True, user_id=user_id)

    conn = get_db_connection()
    cursor = conn.cursor()
    set_name = set_name.upper()
    count = int(count)

    base_query = """
        SELECT m.*,
               CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
               CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
               mb.revision_status as mistake_status
        FROM mcqs m
        LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
        LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
        WHERE m.set_name = ?
    """
    params = [user_id, user_id, set_name]

    if trap_category:
        base_query += " AND m.trap_category = ?"
        params.append(str(trap_category).strip())
    if question_type:
        base_query += " AND m.question_type = ?"
        params.append(str(question_type).strip())
    if cognitive_level:
        base_query += " AND COALESCE(m.cognitive_level, 0) = ?"
        params.append(int(cognitive_level))
    if amendment_only:
        base_query += " AND COALESCE(m.amendment_sensitive, 0) = 1"

    if mode == 'last_mile':
        from app.domain.academic_quality import rank_last_mile_mcqs
        if chapter_code and chapter_code != 'all':
            codes = [c.strip() for c in str(chapter_code).split(',') if c.strip() and c.strip().lower() != 'all']
            if codes:
                base_query += f" AND m.chapter_code IN ({','.join(['?'] * len(codes))})"
                params.extend(codes)
        cursor.execute(base_query, params)
        pool = [dict(r) for r in cursor.fetchall()]
        cursor.execute(
            "SELECT question_id, attempts, correct_streak, last_result, confidence_trend, mastery, retrievability FROM question_state WHERE user_id = ?",
            (user_id,),
        )
        state_map = {int(dict(r)['question_id']): dict(r) for r in cursor.fetchall()}
        cursor.execute(
            "SELECT mcq_id FROM mistakes_book WHERE user_id = ? AND COALESCE(revision_status, '') != 'Mastered'",
            (user_id,),
        )
        mistake_ids = {int(r[0]) for r in cursor.fetchall()}
        rows = rank_last_mile_mcqs(pool, learner_state_by_id=state_map, mistake_ids=mistake_ids, count=count)
        rows = expand_case_study_groups(cursor, rows, set_name, target_count=count, user_id=user_id)
        conn.close()
        return rows

    if mode == 'important':
        # Match questions tagged with high priority topics or hard difficulty
        base_query += " AND (m.difficulty IN ('Hard', 'Moderate') OR m.source_tag IN ('Offline SPOM Recall', 'ICAI BoS Module'))"
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    elif mode == 'icai':
        base_query += " AND m.source_tag IN ('ICAI BoS Module', 'ICAI Test Your Knowledge', 'ICAI Case Scenario')"
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    elif mode == 'student_recall':
        base_query += " AND m.source_tag = 'Offline SPOM Recall'"
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    elif mode == 'faculty_picked':
        base_query += " AND m.source_tag = 'Faculty Recommended'"
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    elif mode in ('chapter', 'chapters', 'combination'):
        if chapter_code and chapter_code != 'all':
            if isinstance(chapter_code, (list, tuple)):
                codes = [c.strip() for c in chapter_code if c.strip() and c.strip().lower() != 'all']
            elif isinstance(chapter_code, str):
                codes = [c.strip() for c in chapter_code.split(',') if c.strip() and c.strip().lower() != 'all']
            else:
                codes = []

            if len(codes) == 1:
                base_query += " AND m.chapter_code = ?"
                params.append(codes[0])
            elif len(codes) > 1:
                placeholders = ','.join(['?'] * len(codes))
                base_query += f" AND m.chapter_code IN ({placeholders})"
                params.extend(codes)

        if count and count > 0:
            base_query += " ORDER BY RANDOM() LIMIT ?"
            params.append(count)
        else:
            base_query += " ORDER BY RANDOM()"

    elif mode == 'weak_area':
        # Join with mistakes book for this user
        cursor.execute("SELECT DISTINCT chapter_code FROM mistakes_book WHERE set_name = ? AND revision_status != 'Mastered' AND user_id = ?", (set_name, user_id))
        weak_chaps = [r[0] for r in cursor.fetchall()]
        if weak_chaps:
            placeholders = ','.join(['?'] * len(weak_chaps))
            base_query += f" AND m.chapter_code IN ({placeholders})"
            params.extend(weak_chaps)
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    elif mode in ('conceptual', 'conceptual_due'):
        if scope == 'all':
            base_query = """
                SELECT m.*,
                       CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
                       CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
                       mb.revision_status as mistake_status
                FROM mcqs m
                LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
                LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
                LEFT JOIN question_state qs ON m.id = qs.question_id AND qs.user_id = ?
                WHERE COALESCE(m.visibility, 'global') = 'global'
                  AND m.source_tag = 'Conceptual Framework'
            """
            params = [user_id, user_id, user_id]
        else:
            base_query = """
                SELECT m.*,
                       CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
                       CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
                       mb.revision_status as mistake_status
                FROM mcqs m
                LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
                LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
                LEFT JOIN question_state qs ON m.id = qs.question_id AND qs.user_id = ?
                WHERE m.set_name = ?
                  AND COALESCE(m.visibility, 'global') = 'global'
                  AND m.source_tag = 'Conceptual Framework'
            """
            params = [user_id, user_id, user_id, set_name]
        if mode == 'conceptual_due':
            base_query += " AND (qs.question_id IS NULL OR COALESCE(qs.mastery, '') != 'Mastered' OR mb.id IS NOT NULL)"
        if chapter_code and chapter_code != 'all':
            base_query += " AND m.chapter_code = ?"
            params.append(chapter_code)
        base_query += " ORDER BY COALESCE(mistake_count, 0) DESC, RANDOM() LIMIT ?"
        params.append(count)

    elif mode == 'case_scenarios':
        base_query += " AND m.is_case_study = 1"
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    elif mode == 'adaptive':
        # Mix of mistakes book questions + unattempted for this user
        base_query += " ORDER BY mistake_count DESC, RANDOM() LIMIT ?"
        params.append(count)

    else: # mixed or rapid_blitz
        base_query += " ORDER BY RANDOM() LIMIT ?"
        params.append(count)

    cursor.execute(base_query, params)
    rows = [dict(r) for r in cursor.fetchall()]

    # Fallback if specific filter yielded fewer questions than requested
    # (Skip fallback for conceptual mode or explicit academic filters so non-matching items never dilute the deck)
    if len(rows) < count and mode not in ('conceptual', 'conceptual_due', 'last_mile') and not has_acad_filter:
        fallback_query = """
            SELECT m.*,
                   CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
                   CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
                   mb.revision_status as mistake_status
            FROM mcqs m
            LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
            LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
            WHERE m.set_name = ?
            ORDER BY RANDOM() LIMIT ?
        """
        cursor.execute(fallback_query, (user_id, user_id, set_name, count))
        rows = [dict(r) for r in cursor.fetchall()]

    rows = expand_case_study_groups(cursor, rows, set_name, target_count=count, user_id=user_id)
    conn.close()
    return rows


def get_conceptual_summary(user_id='default'):
    """Return single-source-of-truth Conceptual Framework deck counts and mastery across all 8 papers."""
    user_id = (user_id or 'default').strip()
    paper_order = ['FR', 'AFM', 'AUDIT', 'DT', 'IDT', 'IBS', 'A', 'B']
    paper_meta = {
        'FR':    {'label': 'Paper 1 · FR', 'themes': ['Prudence & Neutrality', 'Asset/Liability 2020 CF', 'Measurement Bases', 'OCI Recycling', 'Capital Maintenance', 'Derecognition']},
        'AFM':   {'label': 'Paper 2 · AFM', 'themes': ['Miller (1977) Taxes', 'Real Options', 'CAPM vs APT', 'Bond Immunization', 'EMH Tiers']},
        'AUDIT': {'label': 'Paper 3 · Audit', 'themes': ['Assurance Levels', 'Audit Risk Model', 'Qualitative Materiality', 'Scepticism', 'Code of Ethics Threats']},
        'DT':    {'label': 'Paper 4 · DT', 'themes': ['Juridical vs Economic DT', 'GAAR vs Planning', 'Real Income Theory', 'Diversion vs Application', 'Capital vs Revenue']},
        'IDT':   {'label': 'Paper 5 · IDT', 'themes': ['Destination Principle', 'Zero-Rated vs Exempt', 'Supply & Sch II', 'Sec 17(5) Rationale', 'RCM vs ECO 9(5)', 'Unjust Enrichment']},
        'IBS':   {'label': 'Paper 6 · IBS', 'themes': ['<IR> Six Capitals', 'Ind AS 103 × 12 DTL', 'Ind AS 116 × GST × SA 570']},
        'A':     {'label': 'SPOM Set A · Law', 'themes': ['Corporate Veil', 'Turquand & Forgery', 'Ultra Vires', 'IBC CoC Wisdom']},
        'B':     {'label': 'SPOM Set B · SCPM', 'themes': ['Relevant Costing', 'Target Costing', 'Throughput Accounting', 'Transfer Pricing Band']},
    }
    set_to_code = {'A': 'LAW_SPOM', 'B': 'SCPM_SPOM'}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, code, name, paper_number FROM subjects")
        subj_by_code = {str(dict(r)['code']).upper(): dict(r) for r in cur.fetchall()}

        cur.execute(
            """
            SELECT m.set_name,
                   COUNT(*) AS total,
                   SUM(CASE WHEN qs.question_id IS NOT NULL AND COALESCE(qs.attempts, 0) > 0 THEN 1 ELSE 0 END) AS attempted,
                   SUM(CASE WHEN qs.mastery = 'Mastered' THEN 1 ELSE 0 END) AS mastered,
                   SUM(CASE WHEN mb.id IS NOT NULL AND COALESCE(mb.revision_status, '') != 'Mastered' THEN 1 ELSE 0 END) AS weak
            FROM mcqs m
            LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
            LEFT JOIN mistakes_book mb ON mb.mcq_id = m.id AND mb.user_id = ?
            WHERE COALESCE(m.visibility, 'global') = 'global'
              AND m.source_tag = 'Conceptual Framework'
            GROUP BY m.set_name
            """,
            (user_id, user_id),
        )
        rows = {str(dict(r)['set_name']).upper(): dict(r) for r in cur.fetchall()}
    finally:
        conn.close()

    total_all = attempted_all = mastered_all = weak_all = 0
    by_paper = []
    for sn in paper_order:
        r = rows.get(sn)
        if not r or int(r['total'] or 0) == 0:
            continue
        tot = int(r['total'] or 0)
        att = int(r['attempted'] or 0)
        mas = int(r['mastered'] or 0)
        wk = int(r['weak'] or 0)
        total_all += tot
        attempted_all += att
        mastered_all += mas
        weak_all += wk
        sub_code = set_to_code.get(sn, sn)
        sub_row = subj_by_code.get(sub_code) or {}
        meta = paper_meta.get(sn, {'label': sn, 'themes': []})
        by_paper.append({
            'set_name': sn,
            'subject_id': int(sub_row.get('id') or 0),
            'code': sub_code,
            'label': meta['label'],
            'name': sub_row.get('name') or meta['label'],
            'total': tot,
            'attempted': att,
            'mastered': mas,
            'weak': wk,
            'themes': meta['themes'],
        })

    return {
        'total': total_all,
        'attempted': attempted_all,
        'mastered': mastered_all,
        'weak': weak_all,
        'unseen': max(0, total_all - attempted_all),
        'by_paper': by_paper,
    }


def expand_case_study_groups(cursor, selected_rows, set_name, target_count=None, user_id='default'):
    """Ensure every selected case-study MCQ pulls in its complete Case Study group in sequence."""
    if not selected_rows:
        return []
    scenarios = []
    for r in selected_rows:
        sc = (r.get("case_scenario") or "").strip()
        if r.get("is_case_study") and sc and sc not in scenarios:
            scenarios.append(sc)
    group_map = {}
    if scenarios:
        placeholders = ",".join(["?"] * len(scenarios))
        cursor.execute(f"""
            SELECT m.*,
                   CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
                   CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
                   mb.revision_status as mistake_status
            FROM mcqs m
            LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
            LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
            WHERE UPPER(m.set_name) = UPPER(?)
              AND m.is_case_study = 1
              AND m.case_scenario IN ({placeholders})
              AND (m.visibility = 'global' OR m.visibility IS NULL OR m.created_by_user_id = ?)
            ORDER BY m.id ASC
        """, (user_id, user_id, set_name, *scenarios, user_id))
        for gr in cursor.fetchall():
            d = dict(gr)
            sc = (d.get("case_scenario") or "").strip()
            group_map.setdefault(sc, []).append(d)

    out = []
    seen_ids = set()
    seen_scenarios = set()
    for r in selected_rows:
        if target_count and len(out) >= target_count:
            break
        sc = (r.get("case_scenario") or "").strip()
        if r.get("is_case_study") and sc and sc in group_map:
            if sc in seen_scenarios:
                continue
            seen_scenarios.add(sc)
            grp = group_map[sc]
            tot = len(grp)
            for idx, item in enumerate(grp, start=1):
                if item["id"] not in seen_ids:
                    item["case_group_index"] = idx
                    item["case_group_total"] = tot
                    seen_ids.add(item["id"])
                    out.append(item)
        else:
            if r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                out.append(r)
    return out


def group_case_study_pool(selected_rows, full_pool, target_count=None):
    """In-memory helper for mock generation: expand any picked case-study question to its full group."""
    if not selected_rows:
        return []
    by_sc = {}
    for item in full_pool:
        sc = (item.get("case_scenario") or "").strip()
        if item.get("is_case_study") and sc:
            by_sc.setdefault(sc, []).append(item)
    for sc in by_sc:
        by_sc[sc].sort(key=lambda x: x.get("id", 0))

    out = []
    seen_ids = set()
    seen_sc = set()
    for r in selected_rows:
        if target_count and len(out) >= target_count:
            break
        sc = (r.get("case_scenario") or "").strip()
        if r.get("is_case_study") and sc and sc in by_sc:
            if sc in seen_sc:
                continue
            seen_sc.add(sc)
            grp = by_sc[sc]
            tot = len(grp)
            for idx, item in enumerate(grp, start=1):
                if item["id"] not in seen_ids:
                    c = dict(item)
                    c["case_group_index"] = idx
                    c["case_group_total"] = tot
                    seen_ids.add(c["id"])
                    out.append(c)
        else:
            if r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                out.append(dict(r))
    return out


def reset_user_progress(user_id, allow_default=False):
    """Safely reset individual user's mock attempts, bookmarks, mistakes, and flashcards without affecting other users"""
    if not user_id:
        return False
    if user_id == 'default' and not allow_default:
        return False
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM attempts WHERE user_id = ?", (user_id,))
    cursor.execute("DELETE FROM mistakes_book WHERE user_id = ?", (user_id,))
    cursor.execute("DELETE FROM question_progress WHERE user_id = ?", (user_id,))
    cursor.execute("DELETE FROM bookmarks WHERE user_id = ?", (user_id,))
    cursor.execute("DELETE FROM flashcard_progress WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

    return True


def get_exam_readiness(user_id='default', set_name='A'):
    """Calculate an intelligent 0-100% Exam Readiness Score and passing probability"""
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Total questions in set
    cursor.execute("SELECT COUNT(*) FROM mcqs WHERE set_name = ?", (set_name.upper(),))
    total_mcqs = cursor.fetchone()[0] or 1

    # 2. Questions attempted & mastered
    cursor.execute("""
    SELECT 
        COUNT(*) as total_attempted,
        SUM(CASE WHEN last_result = 'correct' THEN 1 ELSE 0 END) as total_correct,
        SUM(CASE WHEN correct_count >= 2 THEN 1 ELSE 0 END) as mastered_mcqs
    FROM question_progress
    WHERE user_id = ? AND set_name = ?
    """, (user_id, set_name.upper()))
    prog = cursor.fetchone()
    attempted_mcqs = prog['total_attempted'] or 0
    correct_mcqs = prog['total_correct'] or 0
    mastered_mcqs = prog['mastered_mcqs'] or 0

    # 3. Mock test attempts
    cursor.execute("""
    SELECT score, max_marks, percentage, passed
    FROM attempts
    WHERE user_id = ? AND set_name = ?
    ORDER BY attempted_at DESC LIMIT 5
    """, (user_id, set_name.upper()))
    recent_mocks = cursor.fetchall()

    # 4. Active mistakes
    cursor.execute("""
    SELECT COUNT(*) FROM mistakes_book
    WHERE user_id = ? AND set_name = ? AND revision_status != 'Mastered'
    """, (user_id, set_name.upper()))
    unmastered_mistakes = cursor.fetchone()[0] or 0

    # 5. Flashcards mastered
    cursor.execute("""
    SELECT COUNT(*) FROM flashcard_progress
    WHERE user_id = ? AND status = 'mastered' AND card_key LIKE ?
    """, (user_id, f"{set_name.upper()}_%"))
    mastered_cards = cursor.fetchone()[0] or 0

    conn.close()

    # Calculate sub-scores:
    # A. Coverage component (0-35 points)
    coverage_pct = min(100.0, (attempted_mcqs / total_mcqs) * 100.0)
    coverage_score = (coverage_pct / 100.0) * 35.0

    # B. Mock Component (0-35 points)
    if recent_mocks:
        avg_mock_pct = sum(r['percentage'] for r in recent_mocks) / len(recent_mocks)
        mock_score = min(35.0, (avg_mock_pct / 100.0) * 35.0)
    else:
        # If no mocks taken yet, use practice accuracy
        practice_acc = (correct_mcqs / max(1, attempted_mcqs)) * 100.0
        mock_score = (practice_acc / 100.0) * 20.0

    # C. Accuracy & Mastery Component (0-20 points)
    accuracy_pct = (correct_mcqs / max(1, attempted_mcqs)) * 100.0 if attempted_mcqs > 0 else 0
    accuracy_score = (accuracy_pct / 100.0) * 20.0

    # D. Flashcard & Retention Component (0-10 points)
    flashcard_score = min(10.0, (mastered_cards / 10.0) * 10.0)

    total_readiness = round(coverage_score + mock_score + accuracy_score + flashcard_score, 1)
    total_readiness = max(5.0, min(99.0, total_readiness))

    # Passing probability estimation (50% cutoff)
    if total_readiness >= 80:
        readiness_status = "Exam Ready"
        passing_prob = min(98, round(total_readiness * 1.05))
        badge_class = "success"
        recommendation = "Excellent mastery! Take a timed 100M Mock to maintain exam rhythm."
    elif total_readiness >= 65:
        readiness_status = "Likely Pass"
        passing_prob = round(total_readiness * 1.02)
        badge_class = "primary"
        recommendation = f"Solid foundation. Clear {unmastered_mistakes} active mistakes in your Mistakes Book to push above 85%."
    elif total_readiness >= 50:
        readiness_status = "Borderline"
        passing_prob = round(total_readiness * 0.95)
        badge_class = "warning"
        recommendation = "You are near the 50% cutoff line. Drill high-weightage chapters to eliminate uncertainty."
    else:
        readiness_status = "High Risk"
        passing_prob = max(15, round(total_readiness * 0.8))
        badge_class = "danger"
        recommendation = "Coverage is currently too low. Review Flashcards and take Chapter Drills before booking slot."

    return {
        "readiness_score": total_readiness,
        "passing_probability": passing_prob,
        "status": readiness_status,
        "badge_class": badge_class,
        "recommendation": recommendation,
        "coverage_pct": round(coverage_pct, 1),
        "attempted_mcqs": attempted_mcqs,
        "total_mcqs": total_mcqs,
        "accuracy_pct": round(accuracy_pct, 1),
        "unmastered_mistakes": unmastered_mistakes,
        "mastered_flashcards": mastered_cards,
        "mocks_taken": len(recent_mocks)
    }


def get_user_preferences(user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            def_sid, _, _ = resolve_subject_context(set_param="A")
            base_prefs = {
                "user_id": user_id,
                "preferred_set": "A",
                "preferred_subject_id": def_sid,
                "target_attempt": "",
                "theme": "system",
                "exam_date": "",
                "daily_goal": 20,
                "daily_goal_questions": 20,
                "daily_goal_minutes": 30,
                "study_intensity": "standard",
                "onboarding_done": 0,
                "prefs": {"density": "comfortable", "font_size": "md", "achievements": True, "reminders": False, "tour_done": False, "widgets": ["countdown", "streak", "heatmap", "mastery"]}
            }
            try:
                from app.domain.icai_schedule import build_schedule_payload
                base_prefs["icai_schedule"] = build_schedule_payload(base_prefs)
            except Exception:
                pass
            return base_prefs
        d = dict(row)
        if not d.get("preferred_subject_id"):
            sid, _, _ = resolve_subject_context(set_param=d.get("preferred_set") or "A")
            d["preferred_subject_id"] = sid
        if not d.get("daily_goal_questions"):
            d["daily_goal_questions"] = d.get("daily_goal") or 20
        if not d.get("daily_goal_minutes"):
            d["daily_goal_minutes"] = 30
        try:
            d["prefs"] = json.loads(d.get("prefs_json") or "{}")
        except Exception:
            d["prefs"] = {}
        try:
            from app.domain.icai_schedule import build_schedule_payload
            d["icai_schedule"] = build_schedule_payload(d)
        except Exception:
            pass
        return d
    finally:
        conn.close()


def save_user_preferences(user_id, data):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cur_p = get_user_preferences(user_id)
        pref_sub_id = data.get("preferred_subject_id")
        if pref_sub_id:
            pref_sub_id, pref_set, _ = resolve_subject_context(subject_id=pref_sub_id)
        else:
            pref_set = (data.get("preferred_set") or cur_p.get("preferred_set") or "A").upper()
            if pref_set not in ("A", "B", "BOTH"):
                pref_set = "A"
            pref_sub_id, _, _ = resolve_subject_context(set_param="A" if pref_set == "BOTH" else pref_set)
        theme = data.get("theme") or cur_p.get("theme") or "system"
        exam_date = data.get("exam_date") if "exam_date" in data else (cur_p.get("exam_date") or "")
        target_attempt = data.get("target_attempt") if "target_attempt" in data else (cur_p.get("target_attempt") or "")
        daily_goal_q = int(data.get("daily_goal_questions") or data.get("daily_goal") or cur_p.get("daily_goal_questions") or cur_p.get("daily_goal") or 20)
        daily_goal_m = int(data.get("daily_goal_minutes") or cur_p.get("daily_goal_minutes") or 30)
        intensity = data.get("study_intensity") or cur_p.get("study_intensity") or "standard"
        onboarding_done = int(data.get("onboarding_done", cur_p.get("onboarding_done", 0)))
        merged_prefs = dict(cur_p.get("prefs") or {})
        if isinstance(data.get("prefs"), dict):
            incoming_sr = data["prefs"].get("study_room_settings")
            for k, v in data["prefs"].items():
                if k == "study_room_settings" and isinstance(v, dict):
                    cur_sr = merged_prefs.get("study_room_settings")
                    sr_merged = dict(cur_sr) if isinstance(cur_sr, dict) else {}
                    sr_merged.update(v)
                    merged_prefs["study_room_settings"] = sr_merged
                else:
                    merged_prefs[k] = v
        if "default_landing" in data:
            from app.domain.personalization import VALID_LANDING_PAGES
            dl = str(data.get("default_landing") or "home").strip().lower()
            if dl not in VALID_LANDING_PAGES:
                raise ValueError("default_landing must be home or study-room.")
            cur_sr = merged_prefs.get("study_room_settings")
            sr_merged = dict(cur_sr) if isinstance(cur_sr, dict) else {}
            sr_merged["default_landing"] = dl
            merged_prefs["study_room_settings"] = sr_merged
        # Merge ICAI schedule (CA Final fixed attempt/group + SPOM Set A/B on-demand dates)
        if any(k in data for k in ("ca_final_attempt", "ca_final_group", "spom_dates", "sync_attempt_date")):
            from app.domain.icai_schedule import (
                SPOM_CODES,
                normalize_ca_final_group,
                resolve_ca_final_exam_date,
                validate_ca_final_attempt,
                validate_spom_date,
            )
            cur_sched = merged_prefs.get("icai_schedule")
            sched = dict(cur_sched) if isinstance(cur_sched, dict) else {}
            cur_spom = dict(sched.get("spom_dates") or {}) if isinstance(sched.get("spom_dates"), dict) else {}
            if "ca_final_attempt" in data:
                att_ok, att_err = validate_ca_final_attempt(data.get("ca_final_attempt"))
                if att_err:
                    raise ValueError(att_err)
                sched["ca_final_attempt"] = att_ok
                target_attempt = att_ok
            if "ca_final_group" in data:
                sched["ca_final_group"] = normalize_ca_final_group(data.get("ca_final_group"))
            if isinstance(data.get("spom_dates"), dict):
                for code in SPOM_CODES:
                    if code in data["spom_dates"]:
                        d_ok, d_err = validate_spom_date(data["spom_dates"].get(code))
                        if d_err:
                            raise ValueError(d_err)
                        cur_spom[code] = d_ok
            sched["spom_dates"] = cur_spom
            merged_prefs["icai_schedule"] = sched
            if data.get("sync_attempt_date") or (
                any(k in data for k in ("ca_final_attempt", "ca_final_group")) and "exam_date" not in data
            ):
                derived_date, _, _ = resolve_ca_final_exam_date(
                    sched.get("ca_final_attempt") or target_attempt,
                    sched.get("ca_final_group") or "both",
                )
                exam_date = derived_date or ""
        cursor.execute("""
        INSERT INTO user_preferences (user_id, preferred_set, preferred_subject_id, target_attempt, theme, exam_date, daily_goal, daily_goal_questions, daily_goal_minutes, study_intensity, onboarding_done, prefs_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id) DO UPDATE SET
            preferred_set = excluded.preferred_set,
            preferred_subject_id = excluded.preferred_subject_id,
            target_attempt = excluded.target_attempt,
            theme = excluded.theme,
            exam_date = excluded.exam_date,
            daily_goal = excluded.daily_goal,
            daily_goal_questions = excluded.daily_goal_questions,
            daily_goal_minutes = excluded.daily_goal_minutes,
            study_intensity = excluded.study_intensity,
            onboarding_done = excluded.onboarding_done,
            prefs_json = excluded.prefs_json,
            updated_at = CURRENT_TIMESTAMP
        """, (user_id, pref_set, pref_sub_id, target_attempt, theme, exam_date, daily_goal_q, daily_goal_q, daily_goal_m, intensity, onboarding_done, json.dumps(merged_prefs)))
        conn.commit()
        return get_user_preferences(user_id)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_dashboard_summary(user_id, set_name='A'):
    """Aggregated dashboard payload: streak (1 grace day), daily goal ring, heatmap, trend, mastery, weak chapters, achievements."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        set_name = (set_name or 'A').upper()
        prefs = get_user_preferences(user_id)

        # Daily activity from attempts + question_progress
        cursor.execute("""
            SELECT CAST(last_attempted_at AS DATE) AS d, COUNT(*) AS c
            FROM question_progress
            WHERE user_id = ? AND last_attempted_at IS NOT NULL
            GROUP BY CAST(last_attempted_at AS DATE)
            ORDER BY d DESC LIMIT 90
        """, (user_id,))
        day_counts = {str(r['d'])[:10]: int(r['c']) for r in cursor.fetchall()}

        today = _utcnow().date()
        today_str = today.isoformat()
        today_count = day_counts.get(today_str, 0)

        # Streak with 1 grace day
        streak = 0
        grace_used = False
        for delta in range(0, 90):
            d_str = (today - timedelta(days=delta)).isoformat()
            if day_counts.get(d_str, 0) > 0:
                streak += 1
            elif delta == 0:
                continue  # today not started yet doesn't break yesterday's streak
            elif not grace_used:
                grace_used = True
            else:
                break

        # Accuracy trend & mock sparkline
        cursor.execute("""
            SELECT id, set_name, mode, score, max_marks, percentage, passed, attempted_at
            FROM attempts
            WHERE user_id = ?
            ORDER BY attempted_at DESC LIMIT 20
        """, (user_id,))
        recent_attempts = [dict(r) for r in cursor.fetchall()]

        # Chapter mastery & weak chapters for selected set
        cursor.execute("""
            SELECT c.code, c.name, c.weightage,
                   COUNT(m.id) AS total_mcqs,
                   SUM(CASE WHEN qp.attempt_count > 0 THEN 1 ELSE 0 END) AS attempted,
                   SUM(CASE WHEN qp.correct_count > 0 THEN qp.correct_count ELSE 0 END) AS total_correct,
                   SUM(CASE WHEN qp.attempt_count > 0 THEN qp.attempt_count ELSE 0 END) AS total_tries
            FROM chapters c
            LEFT JOIN mcqs m ON c.code = m.chapter_code AND c.set_name = m.set_name
            LEFT JOIN question_progress qp ON m.id = qp.mcq_id AND qp.user_id = ?
            WHERE c.set_name = ?
            GROUP BY c.id
            ORDER BY c.order_seq ASC
        """, (user_id, set_name))
        mastery = []
        for r in cursor.fetchall():
            d = dict(r)
            tries = int(d['total_tries'] or 0)
            corr = int(d['total_correct'] or 0)
            acc = round((corr / tries * 100), 1) if tries > 0 else None
            mastery.append({
                "code": d['code'],
                "name": d['name'],
                "weightage": d['weightage'],
                "total_mcqs": int(d['total_mcqs'] or 0),
                "attempted": int(d['attempted'] or 0),
                "accuracy": acc
            })
        weak_chapters = sorted([m for m in mastery if m['accuracy'] is not None and m['accuracy'] < 65], key=lambda x: x['accuracy'])[:4]

        # Revision queue due count
        cursor.execute("""
            SELECT COUNT(*) AS c FROM mistakes_book
            WHERE user_id = ? AND COALESCE(archived, 0) = 0 AND revision_status != 'Mastered'
              AND (next_review_at IS NULL OR next_review_at <= CURRENT_TIMESTAMP)
        """, (user_id,))
        rev_due = int(cursor.fetchone()['c'] or 0)

        # Active sessions for Resume card
        cursor.execute("SELECT id, set_name, mode, current_index, updated_at FROM practice_sessions WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1", (user_id,))
        active_p = cursor.fetchone()
        cursor.execute("SELECT id, set_name, mode, current_index, started_at, duration_seconds FROM mock_sessions WHERE user_id = ? AND status = 'active' ORDER BY started_at DESC LIMIT 1", (user_id,))
        active_m = cursor.fetchone()

        total_q_answered = sum(day_counts.values())
        achievements = [
            {"id": "first_100", "title": "Century Club", "desc": "Answer 100 questions", "unlocked": total_q_answered >= 100, "progress": min(100, total_q_answered)},
            {"id": "streak_7", "title": "7-Day Streak", "desc": "Study 7 days in a row", "unlocked": streak >= 7, "progress": min(7, streak)},
            {"id": "mock_50", "title": "SPOM Pass Ready", "desc": "Score >= 50% in a mock", "unlocked": any(float(a.get("percentage") or 0) >= 50 for a in recent_attempts), "progress": 100 if any(float(a.get("percentage") or 0) >= 50 for a in recent_attempts) else 0},
        ]

        return {
            "preferences": prefs,
            "today_count": today_count,
            "daily_goal": int(prefs.get("daily_goal") or 20),
            "streak_days": streak,
            "grace_used": grace_used,
            "heatmap": day_counts,
            "recent_attempts": recent_attempts,
            "chapter_mastery": mastery,
            "weak_chapters": weak_chapters,
            "revision_due_count": rev_due,
            "resume_practice": dict(active_p) if active_p else None,
            "resume_mock": dict(active_m) if active_m else None,
            "achievements": achievements,
        }
    finally:
        conn.close()


def create_question_report(user_id, mcq_id, reason, details=''):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO question_reports (user_id, mcq_id, reason, details) VALUES (?, ?, ?, ?)",
            (user_id, int(mcq_id), (reason or 'other')[:64], (details or '')[:500])
        )
        rid = cursor.lastrowid
        # Auto-hide question after 3 independent open user reports
        cursor.execute(
            "SELECT COUNT(DISTINCT user_id) AS c FROM question_reports WHERE mcq_id = ? AND status = 'open'",
            (int(mcq_id),)
        )
        rep_cnt = int(cursor.fetchone()['c'] or 0)
        if rep_cnt >= 3:
            cursor.execute("UPDATE mcqs SET visibility = 'under_review' WHERE id = ?", (int(mcq_id),))
        conn.commit()
        return rid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def save_practice_session_state(user_id, set_name, mode, question_ids, responses, current_index=0, elapsed_seconds=0, status='active'):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM practice_sessions WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1", (user_id,))
        row = cursor.fetchone()
        if row:
            sid = row['id']
            cursor.execute("""
                UPDATE practice_sessions
                SET set_name = ?, mode = ?, question_ids_json = ?, responses_json = ?, current_index = ?, elapsed_seconds = ?, status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
            """, (set_name, mode, json.dumps(question_ids), json.dumps(responses), int(current_index), int(elapsed_seconds), status, sid, user_id))
        else:
            cursor.execute("""
                INSERT INTO practice_sessions (user_id, set_name, mode, question_ids_json, responses_json, current_index, elapsed_seconds, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (user_id, set_name, mode, json.dumps(question_ids), json.dumps(responses), int(current_index), int(elapsed_seconds), status))
            sid = cursor.lastrowid
        conn.commit()
        return sid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_active_practice_session(user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM practice_sessions WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1", (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        d['question_ids'] = json.loads(d.get('question_ids_json') or '[]')
        d['responses'] = json.loads(d.get('responses_json') or '{}')
        return d
    finally:
        conn.close()


def start_or_sync_mock_session(user_id, set_name, mode, question_ids=None, responses=None, statuses=None, current_index=0, duration_seconds=10800, tab_switches=0, status='active', session_id=None):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        if session_id:
            cursor.execute("""
                UPDATE mock_sessions
                SET responses_json = ?, statuses_json = ?, current_index = ?, tab_switches = ?, status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
            """, (json.dumps(responses or {}), json.dumps(statuses or []), int(current_index), int(tab_switches), status, int(session_id), user_id))
            conn.commit()
            cursor.execute("SELECT * FROM mock_sessions WHERE id = ? AND user_id = ?", (int(session_id), user_id))
            row = cursor.fetchone()
        else:
            cursor.execute("UPDATE mock_sessions SET status = 'abandoned' WHERE user_id = ? AND status = 'active'", (user_id,))
            cursor.execute("""
                INSERT INTO mock_sessions (user_id, set_name, mode, question_ids_json, responses_json, statuses_json, current_index, duration_seconds, tab_switches, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
            """, (user_id, set_name, mode, json.dumps(question_ids or []), json.dumps(responses or {}), json.dumps(statuses or []), int(current_index), int(duration_seconds), int(tab_switches)))
            sid = cursor.lastrowid
            conn.commit()
            cursor.execute("SELECT * FROM mock_sessions WHERE id = ?", (sid,))
            row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        started = d.get('started_at')
        elapsed = 0
        if started:
            try:
                st_dt = started if isinstance(started, datetime) else datetime.strptime(str(started)[:19], "%Y-%m-%d %H:%M:%S")
                elapsed = max(0, int((_utcnow() - st_dt).total_seconds()))
            except Exception:
                pass
        d['remaining_seconds'] = max(0, int(d.get('duration_seconds') or 10800) - elapsed)
        return d
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def bulk_update_mistakes(user_id, mistake_ids, status=None, archived=None, reason_tag=None):
    if not mistake_ids:
        return 0
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        ids = [int(i) for i in mistake_ids]
        ph = ",".join("?" for _ in ids)
        sets = []
        params = []
        if status is not None:
            sets.append("revision_status = ?")
            params.append(status)
        if archived is not None:
            sets.append("archived = ?")
            params.append(int(archived))
        if reason_tag is not None:
            sets.append("reason_tag = ?")
            params.append(reason_tag)
        if not sets:
            return 0
        sql = f"UPDATE mistakes_book SET {', '.join(sets)} WHERE user_id = ? AND id IN ({ph})"
        cursor.execute(sql, params + [user_id] + ids)
        cnt = cursor.rowcount
        conn.commit()
        return cnt
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_mistakes_analytics(user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COALESCE(reason_tag, 'untagged') AS tag, COUNT(*) AS c
            FROM mistakes_book
            WHERE user_id = ? AND COALESCE(archived, 0) = 0
            GROUP BY COALESCE(reason_tag, 'untagged')
        """, (user_id,))
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def compute_mastery(correct_streak, last_result, last_confidence=None):
    """Single canonical definition of mastery: >= 3 consecutive correct with no 'Guess'."""
    return _domain_compute_mastery(correct_streak, last_result, last_confidence)


def _upsert_question_state_and_daily(cursor, user_id, question_id, mode, selected_option, is_correct, time_taken_sec=0, confidence=None, session_id=None, client_event_id=None, is_mock_submit=False):
    """Append to attempt_events and update derived question_state + daily_stats inside caller's transaction."""
    cursor.execute("""
        INSERT INTO attempt_events (user_id, question_id, mode, selected_option, is_correct, time_taken_sec, confidence, session_id, client_event_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (user_id, int(question_id), mode or 'practice', selected_option, 1 if is_correct else 0, max(0, int(time_taken_sec or 0)), confidence, session_id, client_event_id))

    cursor.execute("""
        SELECT attempts, correct_streak,
               COALESCE(stability, 1.0) AS stability,
               COALESCE(difficulty, 0.5) AS difficulty,
               last_reviewed_at
        FROM question_state WHERE user_id = ? AND question_id = ?
    """, (user_id, int(question_id)))
    qs = cursor.fetchone()
    prev_att = int(qs['attempts']) if qs else 0
    prev_streak = int(qs['correct_streak']) if qs else 0
    prev_stab = float(qs['stability']) if qs and qs['stability'] is not None else 1.0
    prev_diff = float(qs['difficulty']) if qs and qs['difficulty'] is not None else 0.5
    elapsed_days = 0.0
    if qs and qs['last_reviewed_at']:
        try:
            lr = qs['last_reviewed_at']
            if isinstance(lr, str):
                lr = datetime.fromisoformat(lr.replace('Z', '').split('.')[0])
            elapsed_days = max(0.0, (_utcnow() - lr).total_seconds() / 86400.0)
        except Exception:
            elapsed_days = 0.0
    new_streak = (prev_streak + 1) if (is_correct and confidence != 'Guess') else (1 if is_correct else 0)
    last_res = 'correct' if is_correct else 'incorrect'
    mastery = compute_mastery(new_streak, last_res, confidence)
    mem = _domain_update_memory_state(
        prev_stab,
        prev_diff,
        bool(is_correct),
        confidence=confidence,
        time_taken_sec=float(time_taken_sec or 60),
        typical_time_sec=60.0,
        elapsed_days=elapsed_days,
    )
    due_at = mem["next_due"]

    cursor.execute("""
        INSERT INTO question_state (user_id, question_id, attempts, correct_streak, last_result, confidence_trend, due_at, mastery, stability, difficulty, retrievability, last_reviewed_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ON CONFLICT (user_id, question_id) DO UPDATE SET
            attempts = question_state.attempts + 1,
            correct_streak = excluded.correct_streak,
            last_result = excluded.last_result,
            confidence_trend = COALESCE(excluded.confidence_trend, question_state.confidence_trend),
            due_at = excluded.due_at,
            mastery = excluded.mastery,
            stability = excluded.stability,
            difficulty = excluded.difficulty,
            retrievability = excluded.retrievability,
            last_reviewed_at = CURRENT_TIMESTAMP,
            updated_at = CURRENT_TIMESTAMP
    """, (user_id, int(question_id), prev_att + 1, new_streak, last_res, confidence, due_at, mastery, mem["stability"], mem["difficulty"], mem["retrievability"]))

    today_str = _utcnow().date().isoformat()
    cursor.execute("""
        INSERT INTO daily_stats (user_id, stat_date, questions_answered, correct_count, mocks_completed, time_spent_sec)
        VALUES (?, ?, 1, ?, ?, ?)
        ON CONFLICT (user_id, stat_date) DO UPDATE SET
            questions_answered = daily_stats.questions_answered + 1,
            correct_count = daily_stats.correct_count + excluded.correct_count,
            mocks_completed = daily_stats.mocks_completed + excluded.mocks_completed,
            time_spent_sec = daily_stats.time_spent_sec + excluded.time_spent_sec
    """, (user_id, today_str, 1 if is_correct else 0, 1 if is_mock_submit else 0, max(0, int(time_taken_sec or 0))))


def get_unified_question_counts():
    """Single source of truth for global visible MCQ counts across landing & dashboard."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT set_name, COUNT(*) AS c
            FROM mcqs
            WHERE visibility = 'global' OR visibility IS NULL
            GROUP BY set_name
        """)
        counts = {r['set_name']: int(r['c']) for r in cursor.fetchall()}
        cursor.execute("SELECT set_name, COUNT(*) AS c FROM chapters GROUP BY set_name")
        ch_counts = {r['set_name']: int(r['c']) for r in cursor.fetchall()}
        return {
            "set_a_mcqs": counts.get("A", 0),
            "set_b_mcqs": counts.get("B", 0),
            "total_mcqs": counts.get("A", 0) + counts.get("B", 0),
            "set_a_chapters": ch_counts.get("A", 0),
            "set_b_chapters": ch_counts.get("B", 0),
        }
    finally:
        conn.close()


def get_v1_dashboard(user_id, set_name='A'):
    """Single aggregated /api/v1/dashboard endpoint driven by question_state, daily_stats & attempt_events."""
    summary = get_dashboard_summary(user_id, set_name=set_name)
    stats = get_stats(user_id=user_id)
    counts = get_unified_question_counts()
    set_name = (set_name or 'A').upper()

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # Cohort counts directly from single-source-of-truth question_state
        cursor.execute("""
            SELECT
                COUNT(m.id) AS total_set,
                SUM(CASE WHEN qs.question_id IS NULL THEN 1 ELSE 0 END) AS unseen,
                SUM(CASE WHEN qs.mastery = 'needs_practice' THEN 1 ELSE 0 END) AS needs_practice,
                SUM(CASE WHEN qs.mastery = 'mastered' THEN 1 ELSE 0 END) AS mastered,
                SUM(CASE WHEN qs.due_at IS NOT NULL AND qs.due_at <= CURRENT_TIMESTAMP THEN 1 ELSE 0 END) AS due_now
            FROM mcqs m
            LEFT JOIN question_state qs ON m.id = qs.question_id AND qs.user_id = ?
            WHERE m.set_name = ? AND (m.visibility = 'global' OR m.visibility IS NULL)
        """, (user_id, set_name))
        c_row = cursor.fetchone()
        total_set = int((c_row['total_set'] or 0) if c_row else 0)
        unseen = int((c_row['unseen'] or 0) if c_row else 0)
        needs_practice = int((c_row['needs_practice'] or 0) if c_row else 0)
        mastered = int((c_row['mastered'] or 0) if c_row else 0)
        due_now = int((c_row['due_now'] or 0) if c_row else 0)

        # Study plan calculation from exam_date + remaining unseen + due
        prefs = summary.get("preferences") or {}
        exam_date = prefs.get("exam_date") or ""
        days_left = None
        recommended_daily = int(prefs.get("daily_goal") or 20)
        if exam_date:
            try:
                days_left = (datetime.strptime(exam_date[:10], "%Y-%m-%d").date() - _utcnow().date()).days
                eff_days = max(1, days_left)
                recommended_daily = max(5, min(150, int((unseen + due_now + eff_days - 1) // eff_days)))
            except Exception:
                pass
        heatmap_view = _domain_compute_heatmap_mode(days_left)

        # Readiness / passing probability estimate (requires >= 10 attempts)
        cursor.execute("SELECT COUNT(*) AS c, SUM(CASE WHEN last_result = 'correct' THEN 1 ELSE 0 END) AS ok FROM question_state qs JOIN mcqs m ON qs.question_id = m.id WHERE qs.user_id = ? AND m.set_name = ?", (user_id, set_name))
        r_row = cursor.fetchone()
        att_n = int((r_row['c'] or 0) if r_row else 0)
        ok_n = int((r_row['ok'] or 0) if r_row else 0)
        if att_n < 10:
            readiness = {
                "sufficient_data": False,
                "label": "Not enough data yet",
                "probability_pct": None,
                "attempts_needed": 10 - att_n,
                "is_estimate": True,
                "method": "Estimated from chapter-weighted accuracy and mock scores once at least 10 questions are answered."
            }
        else:
            acc = ok_n / att_n
            cov = att_n / max(1, total_set)
            prob = round(min(99.0, max(5.0, (acc * 75.0 + cov * 25.0))), 1)
            readiness = {
                "sufficient_data": True,
                "label": f"{prob}% (Estimate)",
                "probability_pct": prob,
                "attempts_needed": 0,
                "is_estimate": True,
                "method": "Estimated from 75% question accuracy + 25% syllabus coverage."
            }

        cursor.execute("SELECT id, message, is_read, created_at FROM notifications WHERE user_id = ? AND is_read = 0 ORDER BY created_at DESC LIMIT 10", (user_id,))
        notifs = [dict(r) for r in cursor.fetchall()]

        return {
            **summary,
            "stats": stats,
            "counts": counts,
            "cohorts": {
                "total": total_set,
                "unseen": unseen,
                "needs_practice": needs_practice,
                "mastered": mastered,
                "due_now": due_now
            },
            "study_plan": {
                "exam_date": exam_date,
                "days_left": days_left,
                "recommended_daily": recommended_daily,
                "remaining_work": unseen + due_now
            },
            "readiness_estimate": readiness,
            "heatmap_view": heatmap_view,
            "days_left": days_left,
            "today_plan": get_today_plan(user_id, set_name=set_name),
            "notifications": notifs
        }
    finally:
        conn.close()


def get_today_plan(user_id, set_name='A', exam_day_override=False):
    """Build Today's Plan: due reviews, weak-area diagnosis, needle-movers, and Exam-day mode."""
    user_id = (user_id or 'default').strip()
    set_name = (set_name or 'A').upper()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
        today_str = _utcnow().date().isoformat()

        cursor.execute("""
            SELECT COALESCE(m.chapter_code, 'General') AS chapter,
                   COUNT(m.id) AS total_questions,
                   SUM(CASE WHEN qs.attempts > 0 THEN 1 ELSE 0 END) AS attempted,
                   SUM(CASE WHEN qs.last_result = 'correct' THEN 1 ELSE 0 END) AS correct,
                   SUM(CASE WHEN qs.due_at IS NOT NULL AND qs.due_at <= ? THEN 1 ELSE 0 END) AS due_count,
                   MAX(c.weightage) AS weight
            FROM mcqs m
            LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
            LEFT JOIN chapters c ON c.code = m.chapter_code AND c.set_name = m.set_name
            WHERE (m.visibility = 'global' OR m.visibility IS NULL) AND m.set_name = ?
            GROUP BY COALESCE(m.chapter_code, 'General')
        """, (now_str, user_id, set_name))
        ch_rows = []
        for r in cursor.fetchall():
            d = dict(r)
            raw_w = str(d.get('weight') or '')
            m_num = re.search(r'(\d+(?:\.\d+)?)', raw_w)
            d['weight'] = float(m_num.group(1)) if m_num else 10.0
            ch_rows.append(d)

        total_q = sum(int(r['total_questions'] or 0) for r in ch_rows)
        attempted_q = sum(int(r['attempted'] or 0) for r in ch_rows)
        due_now = sum(int(r['due_count'] or 0) for r in ch_rows)
        unseen_q = max(0, total_q - attempted_q)

        cursor.execute("""
            SELECT questions_answered, correct_count, time_spent_sec
            FROM daily_stats WHERE user_id = ? AND stat_date = ?
        """, (user_id, today_str))
        today_row = cursor.fetchone()
        done_today = int(today_row['questions_answered']) if today_row else 0

        cursor.execute("SELECT exam_date, daily_goal FROM user_preferences WHERE user_id = ?", (user_id,))
        pref = cursor.fetchone()
        exam_date = pref['exam_date'] if pref else None
        daily_goal = int(pref['daily_goal'] or 20) if pref else 20
        days_left = None
        if exam_date:
            try:
                d_exam = datetime.strptime(str(exam_date)[:10], "%Y-%m-%d").date()
                days_left = (d_exam - _utcnow().date()).days
            except Exception:
                days_left = None
        heatmap_view = _domain_compute_heatmap_mode(days_left)

        cursor.execute("""
            SELECT ae.is_correct, ae.confidence, ae.time_taken_sec, COALESCE(m.chapter_code, 'General') AS chapter
            FROM attempt_events ae
            JOIN mcqs m ON m.id = ae.question_id
            WHERE ae.user_id = ? AND m.set_name = ?
            ORDER BY ae.created_at DESC
            LIMIT 80
        """, (user_id, set_name))
        recent_events = [dict(r) for r in cursor.fetchall()]
        diagnosis = _domain_diagnose_weak_cause(recent_events, typical_time_sec=60.0)
        needle_movers = _domain_rank_needle_movers(ch_rows, limit=3)

        exam_day_mode = bool(exam_day_override or (days_left is not None and 0 <= days_left <= 7))
        target_today = max(5, min(60, daily_goal))
        due_block = min(due_now, max(5, target_today // 2))
        weak_block = min(max(0, target_today - due_block), 10)
        new_block = max(0, target_today - due_block - weak_block)

        blocks = []
        if due_block > 0:
            blocks.append({"type": "due", "label": "Spaced-repetition reviews due", "count": due_block, "est_minutes": max(3, due_block)})
        if weak_block > 0:
            blocks.append({"type": "weak", "label": "High-yield weak & flagged items", "count": weak_block, "est_minutes": max(4, weak_block)})
        if new_block > 0 and not exam_day_mode:
            blocks.append({"type": "new", "label": "New questions from priority chapters", "count": new_block, "est_minutes": max(4, new_block)})

        exam_day_plan = None
        if exam_day_mode:
            exam_day_plan = {
                "active": True,
                "days_left": days_left,
                "focus": "Consolidation only: spaced-repetition reviews, statutory limits, and Mistakes Book.",
                "checklist": [
                    "Clear all overdue Mistakes Book items",
                    "Review one-page statutory limits & penalties sheet",
                    "Attempt at most 1 timed 40-question or 100-mark mock in Exam Mode",
                    "Avoid starting brand-new low-weight topics within 48 hours of exam",
                ],
                "must_revise_chapters": [m["chapter"] for m in needle_movers],
            }

        return {
            "set_name": set_name,
            "done_today": done_today,
            "daily_target": target_today,
            "due_now": due_now,
            "unseen": unseen_q,
            "days_left": days_left,
            "exam_date": exam_date,
            "heatmap_view": heatmap_view,
            "blocks": blocks,
            "diagnosis": diagnosis,
            "needle_movers": needle_movers,
            "exam_day_mode": exam_day_mode,
            "exam_day_plan": exam_day_plan,
        }
    finally:
        conn.close()


def get_next_session_queue(user_id, set_name='A', limit=15, mode='mixed'):
    """Return an ordered practice queue blending due reviews, mistakes, and priority unseen MCQs."""
    user_id = (user_id or 'default').strip()
    set_name = (set_name or 'A').upper()
    limit = max(1, min(50, int(limit or 15)))
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
        seen_ids = set()
        queue = []

        if mode in ('mixed', 'due', 'review'):
            cursor.execute("""
                SELECT m.*, 'due' AS queue_reason, qs.due_at, COALESCE(qs.retrievability, 1.0) AS retrievability
                FROM mcqs m
                JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
                WHERE (m.visibility = 'global' OR m.visibility IS NULL) AND m.set_name = ?
                  AND qs.due_at IS NOT NULL AND qs.due_at <= ?
                ORDER BY COALESCE(qs.retrievability, 1.0) ASC, qs.due_at ASC
                LIMIT ?
            """, (user_id, set_name, now_str, limit))
            for r in cursor.fetchall():
                d = dict(r)
                seen_ids.add(d['id'])
                queue.append(d)

        if len(queue) < limit and mode in ('mixed', 'weak', 'review'):
            cursor.execute("""
                SELECT m.*, 'weak' AS queue_reason
                FROM mcqs m
                JOIN mistakes_book mb ON mb.mcq_id = m.id AND mb.user_id = ?
                WHERE (m.visibility = 'global' OR m.visibility IS NULL) AND m.set_name = ?
                  AND mb.revision_status != 'Mastered'
                ORDER BY mb.incorrect_count DESC, mb.last_attempted_at ASC
                LIMIT ?
            """, (user_id, set_name, limit - len(queue)))
            for r in cursor.fetchall():
                d = dict(r)
                if d['id'] not in seen_ids:
                    seen_ids.add(d['id'])
                    queue.append(d)

        if len(queue) < limit and mode in ('mixed', 'new'):
            cursor.execute("""
                SELECT m.*, 'new' AS queue_reason
                FROM mcqs m
                LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
                WHERE (m.visibility = 'global' OR m.visibility IS NULL) AND m.set_name = ?
                  AND qs.question_id IS NULL
                ORDER BY m.id ASC
                LIMIT ?
            """, (user_id, set_name, limit - len(queue)))
            for r in cursor.fetchall():
                d = dict(r)
                if d['id'] not in seen_ids:
                    seen_ids.add(d['id'])
                    queue.append(d)

        return {"set_name": set_name, "mode": mode, "count": len(queue), "questions": queue[:limit]}
    finally:
        conn.close()


def get_mock_analytics(user_id, attempt_id):
    """Compute deep post-mock analytics for a user-owned mock attempt (IDOR-safe)."""
    user_id = (user_id or 'default').strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM attempts WHERE id = ? AND user_id = ?", (int(attempt_id), user_id))
        att = cursor.fetchone()
        if not att:
            return None
        att_d = dict(att)
        details = []
        try:
            raw = att_d.get('details_json')
            if raw:
                details = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            details = []

        buckets = {"<=30s": [0, 0], "31-60s": [0, 0], "61-120s": [0, 0], ">120s": [0, 0]}
        chapters = {}
        guess_wrong_marks = 0.0
        unattempted_count = 0
        correct_count = 0
        wrong_count = 0
        diag_inputs = []

        for item in details:
            marks = float(item.get('marks') or 1.0)
            is_att = item.get('is_attempted', True)
            is_ok = bool(item.get('is_correct'))
            t_sec = float(item.get('time_taken_sec') or item.get('time_spent_sec') or 45.0)
            conf = item.get('confidence') or 'Sure'
            ch = str(item.get('chapter_code') or item.get('chapter') or 'General')

            ch_stat = chapters.setdefault(ch, {"chapter": ch, "attempted": 0, "correct": 0, "marks": 0.0, "max_marks": 0.0})
            ch_stat["max_marks"] += marks

            if not is_att:
                unattempted_count += 1
                continue

            ch_stat["attempted"] += 1
            if is_ok:
                correct_count += 1
                ch_stat["correct"] += 1
                ch_stat["marks"] += marks
            else:
                wrong_count += 1
                if conf == 'Guess':
                    guess_wrong_marks += marks

            diag_inputs.append({"is_correct": is_ok, "confidence": conf, "time_taken_sec": t_sec})
            b_key = "<=30s" if t_sec <= 30 else ("31-60s" if t_sec <= 60 else ("61-120s" if t_sec <= 120 else ">120s"))
            buckets[b_key][0] += 1
            if is_ok:
                buckets[b_key][1] += 1

        time_curve = [
            {
                "bucket": k,
                "count": v[0],
                "accuracy_pct": round((v[1] / v[0]) * 100, 1) if v[0] > 0 else None,
            }
            for k, v in buckets.items()
        ]
        chapter_breakdown = sorted(
            [
                {
                    **c,
                    "accuracy_pct": round((c["correct"] / c["attempted"]) * 100, 1) if c["attempted"] > 0 else None,
                }
                for c in chapters.values()
            ],
            key=lambda x: (x["accuracy_pct"] if x["accuracy_pct"] is not None else 101.0),
        )
        diag = _domain_diagnose_weak_cause(diag_inputs)
        weakest_chs = [c["chapter"] for c in chapter_breakdown if c["accuracy_pct"] is not None and c["accuracy_pct"] < 60][:2]
        actions = [diag["action"]]
        if weakest_chs:
            actions.append(f"Revise lowest-scoring chapters first: {', '.join(weakest_chs)}.")
        if guess_wrong_marks > 0:
            actions.append(f"Eliminate low-confidence guesses ({guess_wrong_marks:.1f} marks missed on Guess-tagged items).")
        elif unattempted_count > 0:
            actions.append(f"Work on pacing to attempt the {unattempted_count} skipped items.")

        return {
            "attempt_id": att_d["id"],
            "score": att_d.get("score"),
            "total_marks": att_d.get("total_marks"),
            "set_name": att_d.get("set_name"),
            "created_at": att_d.get("created_at"),
            "correct_count": correct_count,
            "wrong_count": wrong_count,
            "unattempted_count": unattempted_count,
            "marks_missed_guessing": round(guess_wrong_marks, 1),
            "time_curve": time_curve,
            "chapter_breakdown": chapter_breakdown,
            "diagnosis": diag,
            "action_list": actions[:3],
        }
    finally:
        conn.close()


def get_user_notes(user_id, query='', target_type=''):
    """List private user notes with optional search query and target_type filter."""
    user_id = (user_id or 'default').strip()
    q = (query or '').strip().lower()
    t = (target_type or '').strip().lower()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        sql = "SELECT id, target_type, target_id, title, body, updated_at FROM user_notes WHERE user_id = ?"
        params = [user_id]
        if t in ('mcq', 'handbook'):
            sql += " AND target_type = ?"
            params.append(t)
        sql += " ORDER BY updated_at DESC"
        cursor.execute(sql, tuple(params))
        rows = [dict(r) for r in cursor.fetchall()]
        if q:
            rows = [r for r in rows if q in (r.get('title') or '').lower() or q in (r.get('body') or '').lower()]
        return rows
    finally:
        conn.close()


def upsert_user_note(user_id, target_type, target_id, title='', body=''):
    """Create or update a private note for a user."""
    user_id = (user_id or 'default').strip()
    t = (target_type or 'mcq').strip().lower()
    if t not in ('mcq', 'handbook'):
        t = 'mcq'
    tid = str(target_id or '').strip()
    if not tid:
        return None
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO user_notes (user_id, target_type, target_id, title, body, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT (user_id, target_type, target_id) DO UPDATE SET
                title = excluded.title,
                body = excluded.body,
                updated_at = CURRENT_TIMESTAMP
        """, (user_id, t, tid, (title or '')[:200], (body or '')[:8000]))
        conn.commit()
        cursor.execute("SELECT id, target_type, target_id, title, body, updated_at FROM user_notes WHERE user_id = ? AND target_type = ? AND target_id = ?", (user_id, t, tid))
        row = cursor.fetchone()
        return dict(row) if row else None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_user_note(user_id, note_id):
    """Delete a user-owned note."""
    user_id = (user_id or 'default').strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM user_notes WHERE id = ? AND user_id = ?", (int(note_id), user_id))
        deleted = cursor.rowcount > 0
        conn.commit()
        return deleted
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_unified_review_queue(user_id, set_name='A', limit=30):
    """Merge due reviews, mistakes book, and starred bookmarks into one prioritized list."""
    user_id = (user_id or 'default').strip()
    set_name = (set_name or 'A').upper()
    limit = max(1, min(100, int(limit or 30)))
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("""
            SELECT m.id, m.set_name, m.chapter_code, m.question_text, m.review_status, m.amendment_note,
                   qs.mastery, qs.due_at, qs.retrievability,
                   CASE WHEN mb.mcq_id IS NOT NULL AND mb.revision_status != 'Mastered' THEN 1 ELSE 0 END AS is_mistake,
                   CASE WHEN b.mcq_id IS NOT NULL THEN 1 ELSE 0 END AS is_starred,
                   CASE WHEN qs.due_at IS NOT NULL AND qs.due_at <= ? THEN 1 ELSE 0 END AS is_due
            FROM mcqs m
            LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
            LEFT JOIN mistakes_book mb ON mb.mcq_id = m.id AND mb.user_id = ?
            LEFT JOIN bookmarks b ON b.mcq_id = m.id AND b.user_id = ?
            WHERE (m.visibility = 'global' OR m.visibility IS NULL) AND m.set_name = ?
              AND (
                  (qs.due_at IS NOT NULL AND qs.due_at <= ?)
                  OR (mb.mcq_id IS NOT NULL AND mb.revision_status != 'Mastered')
                  OR (b.mcq_id IS NOT NULL)
              )
            ORDER BY is_due DESC, is_mistake DESC, COALESCE(qs.retrievability, 1.0) ASC
            LIMIT ?
        """, (now_str, user_id, user_id, user_id, set_name, now_str, limit))
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def create_server_mock_session(user_id, set_name, mode, questions, shuffle_options=True, duration_seconds=10800):
    """Create a server-authoritative mock session; never send answer keys to the client."""
    user_id = (user_id or 'default').strip()
    set_name = (set_name or 'A').upper()
    q_ids = []
    option_map = {}
    sanitized = []

    for idx, q in enumerate(questions):
        qid = int(q['id'])
        q_ids.append(qid)
        opts = [
            {"orig": "A", "text": q.get('option_a', '')},
            {"orig": "B", "text": q.get('option_b', '')},
            {"orig": "C", "text": q.get('option_c', '')},
            {"orig": "D", "text": q.get('option_d', '')},
        ]
        if shuffle_options:
            random.shuffle(opts)
        q_omap = {}
        client_opts = []
        for pos, opt_obj in enumerate(opts):
            oid = f"opt_{qid}_{pos}_{secrets.token_hex(3)}"
            q_omap[oid] = opt_obj["orig"]
            client_opts.append({"id": oid, "text": opt_obj["text"]})
        option_map[str(qid)] = q_omap

        sanitized.append({
            "id": qid,
            "q_index": idx + 1,
            "set_name": q.get('set_name', set_name),
            "section_group": q.get('section_group', ''),
            "section_title": q.get('section_title', q.get('section_group', '')),
            "chapter_code": q.get('chapter_code', ''),
            "chapter_name": q.get('chapter_name', ''),
            "topic": q.get('topic', ''),
            "subtopic": q.get('subtopic', ''),
            "marks": q.get('marks', 2),
            "is_case_study": int(q.get('is_case_study') or 0),
            "case_scenario": q.get('case_scenario', ''),
            "case_group_index": q.get('case_group_index'),
            "case_group_total": q.get('case_group_total'),
            "question": q.get('question', ''),
            "options": client_opts,
            "option_a": client_opts[0]["text"],
            "option_b": client_opts[1]["text"],
            "option_c": client_opts[2]["text"],
            "option_d": client_opts[3]["text"],
            "review_status": q.get('review_status', 'Reviewed'),
            "amendment_note": q.get('amendment_note'),
            "question_type": q.get('question_type') or '',
            "cognitive_level": int(q.get('cognitive_level') or 0),
            "trap_category": q.get('trap_category') or '',
            "amendment_sensitive": int(q.get('amendment_sensitive') or 0),
            "attempt": q.get('attempt') or '',
        })

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE mock_sessions SET status = 'abandoned' WHERE user_id = ? AND status = 'active'", (user_id,))
        cursor.execute("""
            INSERT INTO mock_sessions (user_id, set_name, mode, question_ids_json, option_map_json, responses_json, statuses_json, current_index, duration_seconds, status)
            VALUES (?, ?, ?, ?, ?, '{}', '[]', 0, ?, 'active')
        """, (user_id, set_name, mode, json.dumps(q_ids), json.dumps(option_map), int(duration_seconds or 10800)))
        sid = cursor.lastrowid
        conn.commit()
        return sid, sanitized
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def score_server_mock_session(user_id, session_id, responses, time_taken_seconds=0, tab_switches=0, confidence_map=None, time_map=None):
    """Score a mock session authoritatively on the server; reject wrong-Set or foreign questions."""
    user_id = (user_id or 'default').strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM mock_sessions WHERE id = ? AND user_id = ?", (int(session_id), user_id))
        sess = cursor.fetchone()
        if not sess:
            return None, "Mock session not found."
        if sess['status'] == 'submitted':
            return None, "Mock session already submitted."

        set_name = (sess['set_name'] or 'A').upper()
        mode = sess['mode'] or 'full_mock_50'
        q_ids = json.loads(sess['question_ids_json'] or '[]')
        option_map = json.loads(sess['option_map_json'] or '{}')

        if not q_ids:
            return None, "Mock session has no questions."

        # Reject any response key not in the session
        resp_dict = responses if isinstance(responses, dict) else {}
        q_id_strs = {str(q) for q in q_ids}
        for rk in resp_dict.keys():
            if str(rk) not in q_id_strs:
                return None, f"Question {rk} does not belong to this session."

        ph = ",".join("?" for _ in q_ids)
        cursor.execute(f"SELECT * FROM mcqs WHERE id IN ({ph})", tuple(q_ids))
        db_mcqs = {int(r['id']): dict(r) for r in cursor.fetchall()}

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
        conf_map = confidence_map if isinstance(confidence_map, dict) else {}
        t_map = time_map if isinstance(time_map, dict) else {}

        for qid in q_ids:
            m = db_mcqs.get(int(qid))
            if not m or (m.get('set_name') or '').upper() != set_name:
                return None, f"Question {qid} does not belong to Set {set_name}."

            marks = float(m.get('marks') or 2)
            max_marks += marks
            sec_group = m.get('section_group') or ''
            ch_code = m.get('chapter_code') or 'GEN'
            is_part1 = "Part I" in sec_group
            if is_part1:
                part1_max += marks
            else:
                part2_max += marks

            cb = chapter_breakdown.setdefault(ch_code, {
                "name": ch_code, "section_group": sec_group,
                "total": 0, "correct": 0, "incorrect": 0, "unattempted": 0, "score": 0.0, "max_marks": 0.0
            })
            cb["total"] += 1
            cb["max_marks"] += marks

            q_omap = option_map.get(str(qid), {})
            raw_sel = str(resp_dict.get(str(qid)) or '').strip()
            orig_sel_key = q_omap.get(raw_sel) if raw_sel in q_omap else (raw_sel.upper() if raw_sel.upper() in ('A', 'B', 'C', 'D') and not q_omap else None)
            correct_orig = (m.get('correct_option') or 'A').strip().upper()
            is_attempted = orig_sel_key in ('A', 'B', 'C', 'D')
            is_correct = bool(is_attempted and orig_sel_key == correct_orig)

            if is_attempted:
                if is_correct:
                    total_score += marks
                    correct_count += 1
                    cb["correct"] += 1
                    cb["score"] += marks
                    if is_part1:
                        part1_score += marks
                    else:
                        part2_score += marks
                else:
                    incorrect_count += 1
                    cb["incorrect"] += 1
            else:
                unattempted_count += 1
                cb["unattempted"] += 1

            correct_oid = next((k for k, v in q_omap.items() if v == correct_orig), correct_orig)
            evaluated_items.append({
                "id": qid,
                "question": m.get('question', ''),
                "chapter_code": ch_code,
                "section_group": sec_group,
                "marks": marks,
                "is_attempted": is_attempted,
                "is_correct": is_correct,
                "selected_option_id": raw_sel if is_attempted else None,
                "selected_option": orig_sel_key if is_attempted else None,
                "correct_option_id": correct_oid,
                "correct_option": correct_orig,
                "option_a": m.get('option_a', ''),
                "option_b": m.get('option_b', ''),
                "option_c": m.get('option_c', ''),
                "option_d": m.get('option_d', ''),
                "section_ref": m.get('section_ref', ''),
                "exam_tip": m.get('exam_tip', ''),
                "correct_text": m.get(f"option_{correct_orig.lower()}", ""),
                "selected_text": m.get(f"option_{orig_sel_key.lower()}", "") if is_attempted else "",
                "orig_sel_key": orig_sel_key,
                "explanation": m.get('explanation', ''),
                "confidence": conf_map.get(str(qid)),
                "time_taken_sec": int(t_map.get(str(qid)) or 0),
            })

        cursor.execute("UPDATE mock_sessions SET status = 'submitted', tab_switches = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (int(tab_switches or 0), int(session_id)))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    percentage = round((total_score / max_marks) * 100, 1) if max_marks > 0 else 0.0
    result_payload = {
        "session_id": int(session_id),
        "set_name": set_name,
        "mode": mode,
        "total_questions": len(q_ids),
        "attempted": correct_count + incorrect_count,
        "correct": correct_count,
        "incorrect": incorrect_count,
        "unattempted": unattempted_count,
        "score": round(total_score, 2),
        "max_marks": round(max_marks, 2),
        "percentage": percentage,
        "passed": percentage >= 50.0,
        "time_taken_seconds": int(time_taken_seconds or 0),
        "part1_score": round(part1_score, 2),
        "part1_max": round(part1_max, 2),
        "part2_score": round(part2_score, 2),
        "part2_max": round(part2_max, 2),
        "chapter_breakdown": list(chapter_breakdown.values()),
        "evaluated_items": evaluated_items,
    }
    return result_payload, None


def create_server_drill_session(user_id, set_name, mode, questions, shuffle_options=True):
    """Create a server-bound drill session without leaking answer keys before checking."""
    user_id = (user_id or 'default').strip()
    set_name = (set_name or 'A').upper()
    q_ids = []
    option_map = {}
    sanitized = []

    for idx, q in enumerate(questions):
        qid = int(q['id'])
        q_ids.append(qid)
        opts = [
            {"orig": "A", "text": q.get('option_a', '')},
            {"orig": "B", "text": q.get('option_b', '')},
            {"orig": "C", "text": q.get('option_c', '')},
            {"orig": "D", "text": q.get('option_d', '')},
        ]
        if shuffle_options:
            random.shuffle(opts)
        q_omap = {}
        client_opts = []
        for pos, opt_obj in enumerate(opts):
            oid = f"opt_{qid}_{pos}_{secrets.token_hex(3)}"
            q_omap[oid] = opt_obj["orig"]
            client_opts.append({"id": oid, "text": opt_obj["text"]})
        option_map[str(qid)] = q_omap
        sanitized.append({
            "id": qid,
            "q_index": idx + 1,
            "set_name": q.get('set_name', set_name),
            "section_group": q.get('section_group', ''),
            "chapter_code": q.get('chapter_code', ''),
            "topic": q.get('topic', ''),
            "subtopic": q.get('subtopic', ''),
            "is_case_study": int(q.get('is_case_study') or 0),
            "case_scenario": q.get('case_scenario', ''),
            "case_group_index": q.get('case_group_index'),
            "case_group_total": q.get('case_group_total'),
            "question": q.get('question', ''),
            "options": client_opts,
            "option_a": client_opts[0]["text"],
            "option_b": client_opts[1]["text"],
            "option_c": client_opts[2]["text"],
            "option_d": client_opts[3]["text"],
            "marks": q.get('marks', 2),
            "source_badge": q.get('source_badge', ''),
            "review_status": q.get('review_status', 'Reviewed'),
            "amendment_note": q.get('amendment_note'),
            "question_type": q.get('question_type') or '',
            "cognitive_level": int(q.get('cognitive_level') or 0),
            "trap_category": q.get('trap_category') or '',
            "amendment_sensitive": int(q.get('amendment_sensitive') or 0),
            "attempt": q.get('attempt') or '',
        })

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE practice_sessions SET status = 'abandoned' WHERE user_id = ? AND status = 'active'", (user_id,))
        cursor.execute("""
            INSERT INTO practice_sessions (user_id, set_name, mode, question_ids_json, option_map_json, responses_json, current_index, status)
            VALUES (?, ?, ?, ?, ?, '{}', 0, 'active')
        """, (user_id, set_name, mode, json.dumps(q_ids), json.dumps(option_map)))
        sid = cursor.lastrowid
        conn.commit()
        return sid, sanitized
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_server_drill_answer(user_id, session_id, mcq_id, selected_option_id, confidence=None, time_spent_sec=0, client_event_id=None):
    """Verify a single drill question against the server session & Set, then record attempt."""
    user_id = (user_id or 'default').strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM practice_sessions WHERE id = ? AND user_id = ?", (int(session_id), user_id))
        sess = cursor.fetchone()
        if not sess:
            return None, ("Practice session not found.", 404)
        set_name = (sess['set_name'] or 'A').upper()
        q_ids = json.loads(sess['question_ids_json'] or '[]')
        if int(mcq_id) not in [int(x) for x in q_ids]:
            return None, ("Question does not belong to this drill session.", 400)

        cursor.execute("SELECT * FROM mcqs WHERE id = ?", (int(mcq_id),))
        m = cursor.fetchone()
        if not m or (set_name != 'ALL' and (m['set_name'] or '').upper() != set_name):
            return None, (f"Question does not belong to Set {set_name}.", 400)
        m_dict = dict(m)

        option_map = json.loads(sess['option_map_json'] or '{}')
        q_omap = option_map.get(str(mcq_id), {})
        sel_str = str(selected_option_id or '').strip()
        orig_sel = q_omap.get(sel_str)
        if not orig_sel and sel_str.upper() in ('A', 'B', 'C', 'D') and not q_omap:
            orig_sel = sel_str.upper()
        if orig_sel not in ('A', 'B', 'C', 'D'):
            return None, ("Invalid option selection.", 400)

        correct_orig = (m_dict.get('correct_option') or 'A').strip().upper()
        is_correct = (orig_sel == correct_orig)
        selected_text = m_dict.get(f"option_{orig_sel.lower()}", "")
        correct_text = m_dict.get(f"option_{correct_orig.lower()}", "")
        correct_oid = next((k for k, v in q_omap.items() if v == correct_orig), correct_orig)

        rec = record_practice_attempt_atomic(
            user_id=user_id,
            mcq_id=int(mcq_id),
            is_correct=is_correct,
            selected_text=selected_text,
            client_event_id=client_event_id,
            confidence=confidence,
            time_spent_sec=time_spent_sec,
            conn=conn,
            mcq_row=m_dict,
        )
    finally:
        conn.close()

    why_by_oid = {
        oid: m_dict.get(f"why_incorrect_{orig_k.lower()}", "")
        for oid, orig_k in q_omap.items()
    }
    return {
        "mcq_id": int(mcq_id),
        "set_name": set_name,
        "is_correct": is_correct,
        "correct_option_id": correct_oid,
        "correct_text": correct_text,
        "explanation": m_dict.get('explanation', ''),
        "section_ref": m_dict.get('section_ref', ''),
        "exam_tip": m_dict.get('exam_tip', ''),
        "why_incorrect": m_dict.get(f"why_incorrect_{orig_sel.lower()}", "") if not is_correct else "",
        "why_incorrect_by_id": why_by_oid,
        **rec,
    }, None


def get_server_drill_reveals(user_id, session_id):
    """Return answer keys and rationales for an active practice drill session (never CBT mocks)."""
    user_id = (user_id or 'default').strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT question_ids_json, option_map_json FROM practice_sessions WHERE id = ? AND user_id = ?", (int(session_id), user_id))
        sess = cursor.fetchone()
        if not sess:
            return None, ("Practice session not found.", 404)
        q_ids = [int(x) for x in json.loads(sess['question_ids_json'] or '[]')]
        option_map = json.loads(sess['option_map_json'] or '{}')
        if not q_ids:
            return {}, None
        placeholders = ",".join("?" for _ in q_ids)
        cursor.execute(
            f"SELECT id, correct_option, explanation, section_ref, exam_tip, why_incorrect_a, why_incorrect_b, why_incorrect_c, why_incorrect_d FROM mcqs WHERE id IN ({placeholders})",
            tuple(q_ids),
        )
        items = {}
        for r in cursor.fetchall():
            m = dict(r)
            qid = int(m['id'])
            q_omap = option_map.get(str(qid), {})
            correct_orig = (m.get('correct_option') or 'A').strip().upper()
            correct_oid = next((k for k, v in q_omap.items() if v == correct_orig), correct_orig)
            why_by_oid = {
                oid: m.get(f"why_incorrect_{orig_k.lower()}", "")
                for oid, orig_k in q_omap.items()
            }
            items[str(qid)] = {
                "correct_option_id": correct_oid,
                "explanation": m.get('explanation', ''),
                "section_ref": m.get('section_ref', ''),
                "exam_tip": m.get('exam_tip', ''),
                "why_incorrect_by_id": why_by_oid,
            }
        return items, None
    finally:
        conn.close()


# Sibling repository imports bound post-definition to keep module DAG cycle-free
from app.db.content_repo import (
    resolve_subject_context,
)
