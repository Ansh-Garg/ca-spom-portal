"""Syllabus hierarchy (exams/subjects/chapters), topics, MCQs, handbook, flashcards, and research logs."""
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
    _get_db_file,
    db_conn,
    get_db_connection,
)

def get_chapters(set_name=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    if set_name:
        cursor.execute("""
            SELECT c.*, COUNT(m.id) as mcq_count 
            FROM chapters c
            LEFT JOIN mcqs m ON c.code = m.chapter_code AND c.set_name = m.set_name
            WHERE c.set_name = ?
            GROUP BY c.id
            ORDER BY c.order_seq ASC
        """, (set_name.upper(),))
    else:
        cursor.execute("""
            SELECT c.*, COUNT(m.id) as mcq_count 
            FROM chapters c
            LEFT JOIN mcqs m ON c.code = m.chapter_code AND c.set_name = m.set_name
            GROUP BY c.id
            ORDER BY c.set_name ASC, c.order_seq ASC
        """)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def get_topics(set_name=None, chapter_code=None, priority_level=None, search=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM topics WHERE 1=1"
    params = []

    if set_name:
        query += " AND set_name = ?"
        params.append(set_name.upper())
    if chapter_code and chapter_code != 'all':
        query += " AND chapter_code = ?"
        params.append(chapter_code)
    if priority_level and priority_level != 'all':
        query += " AND priority_level = ?"
        params.append(priority_level)
    if search:
        query += " AND (name LIKE ? OR key_provisions LIKE ? OR description LIKE ?)"
        term = f"%{search}%"
        params.extend([term, term, term])

    query += " ORDER BY priority_score DESC, student_reports_count DESC"
    cursor.execute(query, params)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def calculate_priority_score(icai_score, recall_score, faculty_score, case_score, trap_score):
    """
    Explainable Priority Formula:
    ICAI (25%) + Recall (25%) + Faculty (20%) + Case Study (15%) + Trap/Difficulty (15%)
    Total = 0 to 100
    """
    total = round(icai_score + recall_score + faculty_score + case_score + trap_score, 1)
    total = min(100.0, max(0.0, total))
    
    if total >= 85.0:
        level = "Very High Priority"
    elif total >= 70.0:
        level = "High Priority"
    elif total >= 50.0:
        level = "Moderate Priority"
    else:
        level = "Standard Coverage"

    return total, level


def upsert_topic(topic_data):
    conn = get_db_connection()
    cursor = conn.cursor()

    icai = float(topic_data.get('icai_score', 0))
    recall = float(topic_data.get('student_recall_score', 0))
    faculty = float(topic_data.get('faculty_score', 0))
    case = float(topic_data.get('case_score', 0))
    trap = float(topic_data.get('trap_score', 0))

    total, level = calculate_priority_score(icai, recall, faculty, case, trap)

    cursor.execute("""
    INSERT INTO topics (
        set_name, chapter_code, name, subtopic, description,
        icai_score, student_recall_score, faculty_score, case_score, trap_score,
        priority_score, priority_level, student_reports_count, faculty_recs_count,
        icai_question_count, key_provisions, common_traps
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(set_name, chapter_code, name) DO UPDATE SET
        subtopic=excluded.subtopic,
        description=excluded.description,
        icai_score=excluded.icai_score,
        student_recall_score=excluded.student_recall_score,
        faculty_score=excluded.faculty_score,
        case_score=excluded.case_score,
        trap_score=excluded.trap_score,
        priority_score=excluded.priority_score,
        priority_level=excluded.priority_level,
        student_reports_count=excluded.student_reports_count,
        faculty_recs_count=excluded.faculty_recs_count,
        icai_question_count=excluded.icai_question_count,
        key_provisions=excluded.key_provisions,
        common_traps=excluded.common_traps
    """, (
        topic_data.get('set_name', 'A').upper(),
        topic_data.get('chapter_code', ''),
        topic_data.get('name', '').strip(),
        topic_data.get('subtopic', ''),
        topic_data.get('description', ''),
        icai, recall, faculty, case, trap,
        total, level,
        int(topic_data.get('student_reports_count', 0)),
        int(topic_data.get('faculty_recs_count', 0)),
        int(topic_data.get('icai_question_count', 0)),
        topic_data.get('key_provisions', ''),
        topic_data.get('common_traps', '')
    ))
    conn.commit()
    conn.close()


def mark_topic_revised(topic_id, is_revised=1, user_id='default'):
    user_id = (user_id or 'default').strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO topic_revisions (user_id, topic_id, is_revised, last_revised_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, topic_id) DO UPDATE SET
            is_revised = excluded.is_revised,
            last_revised_at = CURRENT_TIMESTAMP
        """, (user_id, topic_id, is_revised))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_study_today_recommendations(set_name='A', limit=5, user_id='default'):
    """
    Intelligent Study Recommendation Algorithm:
    Selects top unrevised topics weighted by priority score,
    plus chapters where the student has recorded mistakes in My Mistakes Book.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = (user_id or 'default').strip()

    # 1. Unrevised High & Very High Priority Topics
    cursor.execute("""
    SELECT t.*, c.name as chapter_name, c.weightage as chapter_weightage
    FROM topics t
    JOIN chapters c ON t.chapter_code = c.code AND t.set_name = c.set_name
    WHERE t.set_name = ? AND t.is_revised = 0
    ORDER BY t.priority_score DESC
    LIMIT ?
    """, (set_name.upper(), limit))
    recs = [dict(r) for r in cursor.fetchall()]

    # 2. Check weak chapters from mistakes
    cursor.execute("""
    SELECT chapter_code, COUNT(*) as mistake_count
    FROM mistakes_book
    WHERE set_name = ? AND revision_status != 'Mastered' AND user_id = ?
    GROUP BY chapter_code
    ORDER BY mistake_count DESC
    LIMIT 3
    """, (set_name.upper(), user_id))
    weak_chapters = [dict(r) for r in cursor.fetchall()]

    conn.close()
    return {
        "recommended_topics": recs,
        "weak_chapters": weak_chapters
    }


def get_mcqs(set_name=None, chapter_code=None, source_tag=None, section_group=None, 
             difficulty=None, verification_status=None, limit=None, random_order=False, user_id='default', subject_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = (user_id or 'default').strip()
    query = """
        SELECT m.*, 
               CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
               CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
               mb.revision_status as mistake_status
        FROM mcqs m
        LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
        LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
        WHERE (m.visibility = 'global' OR m.visibility IS NULL OR m.created_by_user_id = ?)
    """
    params = [user_id, user_id, user_id]
    
    if subject_id is not None:
        query += " AND (m.subject_id = ? OR UPPER(m.set_name) = UPPER(?))"
        params.extend([int(subject_id), str(set_name or '')])
    elif set_name:
        query += " AND m.set_name = ?"
        params.append(set_name.upper())
    if chapter_code and chapter_code != 'all':
        if isinstance(chapter_code, (list, tuple)):
            codes = [c.strip() for c in chapter_code if c.strip() and c.strip().lower() != 'all']
        elif isinstance(chapter_code, str) and ',' in chapter_code:
            codes = [c.strip() for c in chapter_code.split(',') if c.strip() and c.strip().lower() != 'all']
        else:
            codes = [chapter_code.strip()] if str(chapter_code).strip().lower() != 'all' else []
        
        if len(codes) == 1:
            query += " AND m.chapter_code = ?"
            params.append(codes[0])
        elif len(codes) > 1:
            placeholders = ','.join(['?'] * len(codes))
            query += f" AND m.chapter_code IN ({placeholders})"
            params.extend(codes)
    if source_tag and source_tag != 'all':
        query += " AND m.source_tag = ?"
        params.append(source_tag)
    if section_group and section_group != 'all':
        if section_group.strip() in ['Part I', 'Part II']:
            query += " AND m.section_group LIKE ?"
            params.append(f"{section_group.strip()}:%")
        else:
            query += " AND m.section_group LIKE ?"
            params.append(f"%{section_group}%")
    if difficulty and difficulty != 'all':
        query += " AND m.difficulty = ?"
        params.append(difficulty)
    if verification_status and verification_status != 'all':
        query += " AND m.verification_status = ?"
        params.append(verification_status)
        
    if random_order:
        query += " ORDER BY RANDOM()"
    else:
        query += " ORDER BY m.id ASC"
        
    if limit:
        query += f" LIMIT {int(limit)}"
        
    cursor.execute(query, params)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def get_mcq_by_id(mcq_id, user_id='default'):
    conn = get_db_connection()
    cursor = conn.cursor()
    user_id = (user_id or 'default').strip()
    cursor.execute("""
        SELECT m.*, 
               CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END as is_bookmarked,
               CASE WHEN mb.id IS NOT NULL THEN mb.incorrect_count ELSE 0 END as mistake_count,
               mb.revision_status as mistake_status
        FROM mcqs m
        LEFT JOIN bookmarks b ON m.id = b.mcq_id AND b.user_id = ?
        LEFT JOIN mistakes_book mb ON m.id = mb.mcq_id AND mb.user_id = ?
        WHERE m.id = ?
    """, (user_id, user_id, mcq_id))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def add_mcq(data, user_id=None, is_admin=False):
    sid, resolved_code, subj_dict = resolve_subject_context(
        subject_id=data.get('subject_id') or data.get('subject_code'),
        set_param=data.get('set_name', 'A'),
    )
    conn = get_db_connection()
    cursor = conn.cursor()
    
    set_name = resolved_code
    chapter_code = (data.get('chapter_code') or f"{set_name}_GEN").strip()
    
    # Ensure chapter exists in chapters table so newly imported CA Final papers appear immediately
    cursor.execute("SELECT id FROM chapters WHERE code = ?", (chapter_code,))
    if not cursor.fetchone():
        ch_name = (data.get('chapter_name') or data.get('topic') or chapter_code).strip()
        cursor.execute(
            "INSERT INTO chapters (code, name, set_name, weightage, subject_id) VALUES (?, ?, ?, ?, ?)",
            (chapter_code, ch_name, set_name, int(data.get('weightage', 10) or 10), sid)
        )

    section_group = (data.get('section_group') or '').strip()
    if not section_group:
        if set_name == 'A':
            section_group = 'Part II: Economic Laws (30 Marks)' if chapter_code in ['A_FEMA', 'A_IBC', 'A_PMLA_FCRA', 'A_ARB'] else 'Part I: Corporate Laws (70 Marks)'
        elif set_name == 'B':
            section_group = 'Part II: Strategic Performance Management (50 Marks)' if chapter_code in ['B_PERF', 'B_EVA_DIV', 'B_TP', 'B_STD'] else 'Part I: Strategic Cost Management (50 Marks)'
        else:
            section_group = (subj_dict or {}).get('name') or set_name

    if is_admin:
        visibility = 'global'
    elif data.get('submit_for_review'):
        visibility = 'pending_review'
    else:
        visibility = 'private'

    cursor.execute("""
        INSERT INTO mcqs (
            set_name, subject_id, section_group, chapter_code, topic, subtopic, question, 
            option_a, option_b, option_c, option_d, 
            correct_option, marks, explanation, section_ref, 
            exam_tip, source_tag, difficulty, is_case_study, case_scenario,
            why_incorrect_a, why_incorrect_b, why_incorrect_c, why_incorrect_d,
            source_url_or_ref, source_date, verification_status, is_outdated_law, amendment_notes,
            is_user_uploaded, created_by_user_id, visibility
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        set_name,
        sid,
        section_group,
        chapter_code,
        data.get('topic', 'General').strip(),
        data.get('subtopic', '').strip(),
        data.get('question', '').strip(),
        data.get('option_a', '').strip(),
        data.get('option_b', '').strip(),
        data.get('option_c', '').strip(),
        data.get('option_d', '').strip(),
        data.get('correct_option', 'A').upper().strip(),
        int(data.get('marks', 2)),
        data.get('explanation', '').strip(),
        data.get('section_ref', '').strip(),
        data.get('exam_tip', '').strip(),
        data.get('source_tag', 'ICAI BoS Module'),
        data.get('difficulty', 'Moderate'),
        1 if data.get('is_case_study') else 0,
        data.get('case_scenario', '').strip(),
        data.get('why_incorrect_a', '').strip(),
        data.get('why_incorrect_b', '').strip(),
        data.get('why_incorrect_c', '').strip(),
        data.get('why_incorrect_d', '').strip(),
        data.get('source_url_or_ref', '').strip(),
        data.get('source_date', '').strip(),
        data.get('verification_status', 'Verified'),
        1 if data.get('is_outdated_law') else 0,
        data.get('amendment_notes', '').strip(),
        1 if data.get('is_user_uploaded', True) else 0,
        user_id,
        visibility
    ))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return new_id


def delete_mcq(mcq_id, user_id=None, is_admin=False):
    conn = get_db_connection()
    cursor = conn.cursor()
    if is_admin:
        cursor.execute("DELETE FROM mcqs WHERE id = ?", (mcq_id,))
    elif user_id:
        cursor.execute("DELETE FROM mcqs WHERE id = ? AND created_by_user_id = ?", (mcq_id, user_id))
    else:
        conn.close()
        return False
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()

    return deleted


def get_handbook_content(set_name, chapter_code=None, category=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM handbook_content WHERE set_name = ?"
    params = [set_name.upper()]

    if chapter_code and chapter_code != 'all':
        query += " AND chapter_code = ?"
        params.append(chapter_code)
    if category and category != 'all':
        query += " AND category = ?"
        params.append(category)

    cursor.execute(query, params)
    rows = []
    for r in cursor.fetchall():
        d = dict(r)
        d['content'] = json.loads(d['content_json']) if d['content_json'] else {}
        rows.append(d)
    conn.close()
    return rows


def upsert_handbook_content(set_name, chapter_code, category, title, content_data):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO handbook_content (set_name, chapter_code, category, title, content_json, updated_at)
    VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(set_name, chapter_code, category) DO UPDATE SET
        title = excluded.title,
        content_json = excluded.content_json,
        updated_at = CURRENT_TIMESTAMP
    """, (set_name.upper(), chapter_code, category, title, json.dumps(content_data)))
    conn.commit()
    conn.close()


def get_research_records(set_name=None, source_type=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM research_records WHERE 1=1"
    params = []
    if set_name and set_name != 'all':
        query += " AND set_name = ?"
        params.append(set_name.upper())
    if source_type and source_type != 'all':
        query += " AND source_type = ?"
        params.append(source_type)
    query += " ORDER BY created_at DESC"
    cursor.execute(query, params)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def add_research_record(data):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO research_records (
        set_name, source_type, source_author, title, source_url, 
        summary, extracted_topics, reliability_rating, verification_status
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get('set_name', 'A').upper(),
        data.get('source_type', 'Student Recall'),
        data.get('source_author', 'Community'),
        data.get('title', '').strip(),
        data.get('source_url', '').strip(),
        data.get('summary', '').strip(),
        data.get('extracted_topics', '').strip(),
        data.get('reliability_rating', 'High'),
        data.get('verification_status', 'Verified')
    ))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return new_id


def get_syllabus_versions(set_name=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    if set_name:
        cursor.execute("SELECT * FROM syllabus_versions WHERE set_name = ? ORDER BY id DESC", (set_name.upper(),))
    else:
        cursor.execute("SELECT * FROM syllabus_versions ORDER BY set_name ASC, id DESC")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def get_topic_stats(set_name='A'):
    conn = get_db_connection()
    cursor = conn.cursor()
    set_name = set_name.upper()
    
    cursor.execute("SELECT COUNT(*) FROM topics WHERE set_name = ?", (set_name,))
    total_topics = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM topics WHERE set_name = ? AND priority_level = 'Very High Priority'", (set_name,))
    very_high = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM topics WHERE set_name = ? AND priority_level = 'High Priority'", (set_name,))
    high = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM topics WHERE set_name = ? AND priority_level = 'Moderate Priority'", (set_name,))
    moderate = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM topics WHERE set_name = ? AND is_revised = 1", (set_name,))
    revised = cursor.fetchone()[0]

    conn.close()
    return {
        "total_topics": total_topics,
        "very_high_count": very_high,
        "high_count": high,
        "moderate_count": moderate,
        "revised_count": revised,
        "revision_percentage": round((revised / total_topics * 100), 1) if total_topics > 0 else 0.0
    }


def get_flashcards(set_name, chapter_code=None, user_id='default'):
    """Fetch revision flashcards enriched with user mastery status"""
    conn = get_db_connection()
    cursor = conn.cursor()

    query = "SELECT chapter_code, title, content_json FROM handbook_content WHERE set_name = ? AND category = 'flashcards'"
    params = [set_name.upper()]
    if chapter_code and chapter_code != 'all':
        query += " AND chapter_code = ?"
        params.append(chapter_code)

    cursor.execute(query, params)
    rows = cursor.fetchall()

    # Get mastered status map for user
    cursor.execute("SELECT card_key, status FROM flashcard_progress WHERE user_id = ?", (user_id,))
    progress_map = {r['card_key']: r['status'] for r in cursor.fetchall()}

    all_cards = []
    card_counter = 0
    for r in rows:
        ch_code = r['chapter_code']
        cards_list = json.loads(r['content_json']) if r['content_json'] else []
        for idx, card in enumerate(cards_list):
            card_counter += 1
            card_key = f"{set_name}_{ch_code}_{idx}"
            status = progress_map.get(card_key, 'unmastered')
            all_cards.append({
                "id": card_counter,
                "card_key": card_key,
                "chapter_code": ch_code,
                "front": card.get("front", ""),
                "back": card.get("back", ""),
                "tag": card.get("tag", "Statutory Rule"),
                "section": card.get("section", ""),
                "trap": card.get("trap", ""),
                "status": status,
                "is_mastered": status == 'mastered'
            })

    conn.close()
    return all_cards


def update_flashcard_progress(user_id, card_key, status):
    """Save student flashcard mastery state in isolated workspace"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO flashcard_progress (user_id, card_key, status, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, card_key) DO UPDATE SET
            status = excluded.status,
            updated_at = CURRENT_TIMESTAMP
        """, (user_id, card_key, status))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def search_handbook_limits(set_name, query_text):
    """Full-text instant search across limits, formulas, and legal provisions"""
    if not query_text or len(query_text.strip()) < 2:
        return []

    conn = get_db_connection()
    cursor = conn.cursor()
    q_lower = f"%{query_text.strip().lower()}%"

    cursor.execute("""
    SELECT chapter_code, category, title, content_json
    FROM handbook_content
    WHERE set_name = ? AND (LOWER(title) LIKE ? OR LOWER(content_json) LIKE ?)
    """, (set_name.upper(), q_lower, q_lower))

    results = []
    for r in cursor.fetchall():
        ch_code = r['chapter_code']
        cat = r['category']
        title = r['title']
        c_json = json.loads(r['content_json']) if r['content_json'] else {}

        # Search inside limits_table
        if 'limits_table' in c_json:
            for item in c_json['limits_table']:
                combined = f"{item.get('item', '')} {item.get('limit', '')} {item.get('context', '')}".lower()
                if query_text.lower() in combined:
                    results.append({
                        "chapter_code": ch_code,
                        "type": "Statutory Limit",
                        "title": item.get('item', ''),
                        "highlight": item.get('limit', ''),
                        "details": item.get('context', ''),
                        "section": item.get('context', '')
                    })

        # Search inside formulas
        if 'formulas' in c_json:
            for f in c_json['formulas']:
                combined = f"{f.get('name', '')} {f.get('formula', '')}".lower()
                if query_text.lower() in combined:
                    results.append({
                        "chapter_code": ch_code,
                        "type": "Formula / Ratio",
                        "title": f.get('name', ''),
                        "highlight": f.get('formula', ''),
                        "details": "Formula / Model",
                        "section": ch_code
                    })

        # Search inside traps
        if 'traps' in c_json:
            for t in c_json['traps']:
                combined = f"{t.get('trap_title', '')} {t.get('trap_description', '')}".lower()
                if query_text.lower() in combined:
                    results.append({
                        "chapter_code": ch_code,
                        "type": "Exam Trap Alert",
                        "title": t.get('trap_title', ''),
                        "highlight": "Watch out for this trick",
                        "details": t.get('trap_description', ''),
                        "section": ch_code
                    })

        # Search inside core_provisions
        if 'core_provisions' in c_json:
            for p in c_json['core_provisions']:
                combined = f"{p.get('title', '')} {p.get('provision', '')}".lower()
                if query_text.lower() in combined:
                    results.append({
                        "chapter_code": ch_code,
                        "type": "Core Provision",
                        "title": p.get('title', ''),
                        "highlight": "Statutory Rule",
                        "details": p.get('provision', ''),
                        "section": p.get('title', '')
                    })

    conn.close()
    return results[:30]


def get_landing_stats():
    """Public aggregate counts for the landing page (no personal data)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT set_name, COUNT(*) AS c FROM mcqs WHERE visibility = 'global' OR visibility IS NULL GROUP BY set_name")
    counts = {r['set_name']: r['c'] for r in cursor.fetchall()}
    cursor.execute("SELECT set_name, COUNT(*) AS c FROM chapters GROUP BY set_name")
    ch_counts = {r['set_name']: r['c'] for r in cursor.fetchall()}
    cursor.execute("SELECT COUNT(*) AS c FROM users")
    total_learners = int((cursor.fetchone() or {'c': 0})['c'])
    cursor.execute("SELECT COUNT(*) AS c FROM mock_sessions WHERE status = 'submitted'")
    total_mocks = int((cursor.fetchone() or {'c': 0})['c'])
    conn.close()
    total_all = sum(counts.values())
    return {
        "set_a_mcqs": counts.get("A", 0),
        "set_b_mcqs": counts.get("B", 0),
        "total_mcqs": total_all,
        "set_a_chapters": ch_counts.get("A", 0),
        "set_b_chapters": ch_counts.get("B", 0),
        "total_papers": len([k for k, v in counts.items() if v > 0]),
        "total_learners": total_learners,
        "total_mocks": total_mocks,
    }


def subject_code_to_legacy(code):
    """Map canonical subject code to legacy set identifier ('A', 'B', or paper code)."""
    c = (code or "").strip().upper()
    if c == "SCPM_SPOM":
        return "B"
    if c == "LAW_SPOM":
        return "A"
    return c or "A"


_SUBJECT_CTX_CACHE = {}


_SUBJECT_CTX_LOCK = threading.Lock()


_SUBJECT_CTX_TTL = 300.0


def _invalidate_subject_ctx_cache():
    with _SUBJECT_CTX_LOCK:
        _SUBJECT_CTX_CACHE.clear()


def resolve_subject_context(subject_id=None, set_param=None):
    """Resolve (subject_id, legacy_set_name, subject_dict) with 300s in-memory cache to avoid nested pool checkouts."""
    cache_key = (
        str(config.IS_POSTGRES),
        str(_get_db_file() if not config.IS_POSTGRES else ""),
        str(subject_id or "").strip().upper(),
        str(set_param or "").strip().upper(),
    )
    now = time.monotonic()
    with _SUBJECT_CTX_LOCK:
        hit = _SUBJECT_CTX_CACHE.get(cache_key)
        if hit and now < hit[0]:
            return hit[1][0], hit[1][1], dict(hit[1][2])

    with db_conn() as conn:
        cursor = conn.cursor()
        row = None
        if subject_id is not None and str(subject_id).strip() != "":
            val = str(subject_id).strip()
            if val.isdigit():
                cursor.execute("SELECT * FROM subjects WHERE id = ?", (int(val),))
            else:
                cursor.execute("SELECT * FROM subjects WHERE UPPER(code) = ?", (val.upper(),))
            row = cursor.fetchone()
        if not row and set_param:
            sp = str(set_param).strip().upper()
            target_code = "SCPM_SPOM" if sp == "B" else ("LAW_SPOM" if sp == "A" else sp)
            cursor.execute("SELECT * FROM subjects WHERE UPPER(code) = ?", (target_code,))
            row = cursor.fetchone()
        if not row:
            cursor.execute("SELECT * FROM subjects WHERE is_published = 1 ORDER BY id ASC LIMIT 1")
            row = cursor.fetchone()
        if not row:
            res = (1, ("B" if str(set_param or "").upper() == "B" else "A"), {"id": 1, "code": "LAW_SPOM", "name": "Corporate & Economic Laws (SPOM Set A)", "is_published": 1})
        else:
            d = dict(row)
            res = (int(d["id"]), subject_code_to_legacy(d.get("code")), d)

    with _SUBJECT_CTX_LOCK:
        _SUBJECT_CTX_CACHE[cache_key] = (now + _SUBJECT_CTX_TTL, (res[0], res[1], dict(res[2])))
    return res


def set_subject_published(subject_id, is_published):
    """Toggle publication status for a CA Final / SPOM subject."""
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE subjects SET is_published = ? WHERE id = ?", (1 if is_published else 0, int(subject_id)))
        ok = cursor.rowcount > 0
        conn.commit()
    _invalidate_subject_ctx_cache()
    return ok


def get_subjects(user_id=None):
    """Return all CA Final + SPOM subjects with chapter/MCQ counts and user enrollment status."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.id, s.code, s.name, s.paper_number, s.is_published, e.code AS exam_code, e.name AS exam_name,
                   (SELECT COUNT(*) FROM chapters c WHERE c.subject_id = s.id) AS chapter_count,
                   (SELECT COUNT(*) FROM mcqs m WHERE (m.subject_id = s.id OR (m.subject_id IS NULL AND m.set_name = CASE WHEN s.code = 'LAW_SPOM' THEN 'A' WHEN s.code = 'SCPM_SPOM' THEN 'B' ELSE s.code END)) AND (m.visibility = 'global' OR m.visibility IS NULL)) AS mcq_count
            FROM subjects s
            JOIN exams e ON e.id = s.exam_id
            ORDER BY CASE WHEN s.is_published = 1 THEN 0 ELSE 1 END, s.paper_number ASC, s.id ASC
        """)
        rows = [dict(r) for r in cursor.fetchall()]
        enr_map = {}
        if user_id and user_id != "default":
            cursor.execute("SELECT subject_id, is_enrolled, notify_on_launch FROM user_subjects WHERE user_id = ?", (user_id,))
            enr_map = {int(r["subject_id"]): dict(r) for r in cursor.fetchall()}
        has_any_enr = any(v.get("is_enrolled") for v in enr_map.values())
        for r in rows:
            sid = int(r["id"])
            r["is_published"] = bool(r["is_published"])
            if sid in enr_map:
                r["is_enrolled"] = bool(enr_map[sid]["is_enrolled"])
                r["notify_on_launch"] = bool(enr_map[sid]["notify_on_launch"])
            else:
                # Default: published subjects are enrolled if user hasn't customized enrollment yet
                r["is_enrolled"] = bool(r["is_published"]) and not has_any_enr
                r["notify_on_launch"] = False
            r["legacy_set"] = subject_code_to_legacy(r["code"]) if r["code"] in ("LAW_SPOM", "SCPM_SPOM") else None
        return rows
    finally:
        conn.close()


def enroll_user_subject(user_id, subject_id, enroll=True, notify_on_launch=False):
    """Enroll/unsubscribe or register launch interest for a subject."""
    if not user_id or user_id == "default":
        return False, "Authentication required."
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, is_published FROM subjects WHERE id = ?", (int(subject_id),))
        sub = cursor.fetchone()
        if not sub:
            return False, "Subject not found."
        cursor.execute("""
            INSERT INTO user_subjects (user_id, subject_id, is_enrolled, notify_on_launch)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, subject_id) DO UPDATE SET
                is_enrolled = excluded.is_enrolled,
                notify_on_launch = excluded.notify_on_launch
        """, (user_id, int(subject_id), 1 if enroll else 0, 1 if notify_on_launch else 0))
        conn.commit()
        return True, "Subject enrollment updated."
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_subject_chapters_with_mastery(subject_id, user_id="default"):
    """Return chapters for subject_id with weightage and per-user mastery counts."""
    sid, legacy_set, _ = resolve_subject_context(subject_id=subject_id)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT c.id, c.code, c.name, c.section_group, c.weightage, c.order_seq,
                   COUNT(DISTINCT m.id) AS total_mcqs,
                   COUNT(DISTINCT CASE WHEN LOWER(COALESCE(qs.mastery, '')) = 'mastered' THEN m.id END) AS mastered_mcqs,
                   COUNT(DISTINCT CASE WHEN COALESCE(qs.attempts, 0) > 0 THEN m.id END) AS attempted_mcqs
            FROM chapters c
            LEFT JOIN mcqs m ON (m.chapter_id = c.id OR m.chapter_code = c.code) AND (m.visibility = 'global' OR m.visibility IS NULL)
            LEFT JOIN question_state qs ON qs.question_id = m.id AND qs.user_id = ?
            WHERE c.subject_id = ? OR (c.subject_id IS NULL AND c.set_name = ?)
            GROUP BY c.id, c.code, c.name, c.section_group, c.weightage, c.order_seq
            ORDER BY c.order_seq ASC, c.id ASC
        """, (user_id or "default", sid, legacy_set))
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


