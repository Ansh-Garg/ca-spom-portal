"""Database schema initialization and versioned non-destructive migrations (001-007)."""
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
    get_db_connection,
    get_direct_db_connection,
)

def init_db():
    """Initialize or upgrade database schema safely without data loss"""
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Chapters table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chapters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        section_group TEXT NOT NULL,
        weightage TEXT NOT NULL,
        description TEXT,
        youtube_review_tips TEXT,
        icai_resource_link TEXT,
        order_seq INTEGER DEFAULT 0
    )
    """)

    # 2. MCQs table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS mcqs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        section_group TEXT NOT NULL,
        chapter_code TEXT NOT NULL,
        topic TEXT NOT NULL,
        question TEXT NOT NULL,
        option_a TEXT NOT NULL,
        option_b TEXT NOT NULL,
        option_c TEXT NOT NULL,
        option_d TEXT NOT NULL,
        correct_option TEXT NOT NULL,
        marks INTEGER DEFAULT 2,
        explanation TEXT NOT NULL,
        section_ref TEXT,
        exam_tip TEXT,
        source_tag TEXT DEFAULT 'ICAI BoS Module',
        difficulty TEXT DEFAULT 'Moderate',
        is_case_study INTEGER DEFAULT 0,
        case_scenario TEXT,
        is_user_uploaded INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Check and add new columns to mcqs safely
    existing_mcq_cols = _get_table_columns(cursor, "mcqs")
    
    new_mcq_cols = {
        'subtopic': "TEXT DEFAULT ''",
        'why_incorrect_a': "TEXT DEFAULT ''",
        'why_incorrect_b': "TEXT DEFAULT ''",
        'why_incorrect_c': "TEXT DEFAULT ''",
        'why_incorrect_d': "TEXT DEFAULT ''",
        'source_url_or_ref': "TEXT DEFAULT ''",
        'source_date': "TEXT DEFAULT ''",
        'verification_status': "TEXT DEFAULT 'Verified'",
        'is_outdated_law': "INTEGER DEFAULT 0",
        'amendment_notes': "TEXT DEFAULT ''",
        'topic_id': "INTEGER DEFAULT NULL"
    }

    for col, col_def in new_mcq_cols.items():
        if col not in existing_mcq_cols:
            cursor.execute(f"ALTER TABLE mcqs ADD COLUMN {col} {col_def}")

    # 3. Attempts table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        mode TEXT NOT NULL,
        chapter_code TEXT,
        total_questions INTEGER NOT NULL,
        attempted INTEGER NOT NULL,
        correct INTEGER NOT NULL,
        incorrect INTEGER NOT NULL,
        score REAL NOT NULL,
        max_marks REAL NOT NULL,
        percentage REAL NOT NULL,
        passed INTEGER NOT NULL,
        time_taken_seconds INTEGER NOT NULL,
        attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        breakdown_json TEXT,
        responses_json TEXT
    )
    """)

    # 4. Bookmarks table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS bookmarks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mcq_id INTEGER NOT NULL UNIQUE,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (mcq_id) REFERENCES mcqs (id) ON DELETE CASCADE
    )
    """)

    # 5. Topics & Priority Scoring table (Intelligence Engine)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS topics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        chapter_code TEXT NOT NULL,
        name TEXT NOT NULL,
        subtopic TEXT DEFAULT '',
        description TEXT,
        icai_score REAL DEFAULT 0,           -- 25% weight: ICAI study material / TYK relevance
        student_recall_score REAL DEFAULT 0, -- 25% weight: Actual exam recall frequency (Reddit/Quora)
        faculty_score REAL DEFAULT 0,        -- 20% weight: Faculty masterclass recommendations
        case_score REAL DEFAULT 0,           -- 15% weight: ICAI case scenarios & MTPs
        trap_score REAL DEFAULT 0,           -- 15% weight: Conceptual difficulty & traps
        priority_score REAL DEFAULT 0,       -- Sum of weights (0 to 100)
        priority_level TEXT DEFAULT 'Moderate Priority', -- Very High, High, Moderate, Standard
        student_reports_count INTEGER DEFAULT 0,
        faculty_recs_count INTEGER DEFAULT 0,
        icai_question_count INTEGER DEFAULT 0,
        key_provisions TEXT,
        common_traps TEXT,
        is_revised INTEGER DEFAULT 0,
        last_revised_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(set_name, chapter_code, name)
    )
    """)

    # 6. My Mistakes Book table (Performance Tracking & Spaced Revision)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS mistakes_book (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mcq_id INTEGER NOT NULL UNIQUE,
        set_name TEXT NOT NULL,
        chapter_code TEXT NOT NULL,
        incorrect_count INTEGER DEFAULT 1,
        last_selected_option TEXT,
        last_attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        revision_status TEXT DEFAULT 'Unrevised', -- 'Unrevised', 'Reviewed', 'Mastered'
        notes TEXT DEFAULT '',
        FOREIGN KEY (mcq_id) REFERENCES mcqs (id) ON DELETE CASCADE
    )
    """)

    # 7. Research Records table (Research Ingestion & Audit Log)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS research_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        source_type TEXT NOT NULL, -- 'ICAI Official', 'Reddit / Student Recall', 'YouTube / Faculty', 'Educational Forum'
        source_author TEXT,
        title TEXT NOT NULL,
        source_url TEXT,
        summary TEXT NOT NULL,
        extracted_topics TEXT,
        reliability_rating TEXT DEFAULT 'High', -- 'Official / Highest', 'High', 'Moderate'
        verification_status TEXT DEFAULT 'Verified', -- 'Verified', 'Under Review', 'Draft'
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 8. Syllabus & Amendment Versions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS syllabus_versions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        scheme_name TEXT NOT NULL,
        applicable_attempt TEXT NOT NULL,
        amendment_cutoff_date TEXT NOT NULL,
        law_applicable_notes TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 9. Important Topics & Revision Handbook Content
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS handbook_content (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        set_name TEXT NOT NULL,
        chapter_code TEXT NOT NULL,
        category TEXT NOT NULL, -- 'summary', 'quick_sheet', 'formulas_limits', 'confused_concepts', 'exam_traps'
        title TEXT NOT NULL,
        content_json TEXT NOT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(set_name, chapter_code, category)
    )
    """)

    # 10. Question Progress & Bank Coverage Tracking
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS question_progress (
        user_id TEXT NOT NULL DEFAULT 'default',
        mcq_id INTEGER NOT NULL,
        set_name TEXT NOT NULL,
        chapter_code TEXT,
        attempt_count INTEGER DEFAULT 0,
        correct_count INTEGER DEFAULT 0,
        incorrect_count INTEGER DEFAULT 0,
        last_result TEXT,
        last_attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, mcq_id),
        FOREIGN KEY (mcq_id) REFERENCES mcqs (id) ON DELETE CASCADE
    )
    """)

    # 11. User Accounts & Multi-Device Sync (Google Sign-In + Guest Profiles)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        username TEXT,
        auth_type TEXT NOT NULL DEFAULT 'guest',
        password_hash TEXT,
        google_sub TEXT UNIQUE,
        email TEXT,
        name TEXT,
        picture TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_login_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    user_cols = _get_table_columns(cursor, "users")
    if 'username' not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN username TEXT")
    if 'password_hash' not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username) WHERE username IS NOT NULL")

    # Multi-User Migration: Ensure user_id column and constraints exist on all user-scoped tables
    attempt_cols = _get_table_columns(cursor, "attempts")
    if 'user_id' not in attempt_cols:
        cursor.execute("ALTER TABLE attempts ADD COLUMN user_id TEXT DEFAULT 'default'")

    bm_cols = _get_table_columns(cursor, "bookmarks")
    if 'user_id' not in bm_cols:
        cursor.execute("""
        CREATE TABLE bookmarks_v2 (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT DEFAULT 'default',
            mcq_id INTEGER NOT NULL,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, mcq_id),
            FOREIGN KEY (mcq_id) REFERENCES mcqs (id) ON DELETE CASCADE
        )
        """)
        cursor.execute("INSERT OR IGNORE INTO bookmarks_v2 (id, user_id, mcq_id, notes, created_at) SELECT id, 'default', mcq_id, notes, created_at FROM bookmarks")
        cursor.execute("DROP TABLE bookmarks")
        cursor.execute("ALTER TABLE bookmarks_v2 RENAME TO bookmarks")

    mb_cols = _get_table_columns(cursor, "mistakes_book")
    if 'user_id' not in mb_cols:
        cursor.execute("""
        CREATE TABLE mistakes_book_v2 (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT DEFAULT 'default',
            mcq_id INTEGER NOT NULL,
            set_name TEXT NOT NULL,
            chapter_code TEXT NOT NULL,
            incorrect_count INTEGER DEFAULT 1,
            last_selected_option TEXT,
            last_attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            revision_status TEXT DEFAULT 'Unrevised',
            notes TEXT DEFAULT '',
            UNIQUE(user_id, mcq_id),
            FOREIGN KEY (mcq_id) REFERENCES mcqs (id) ON DELETE CASCADE
        )
        """)
        cursor.execute("""
        INSERT OR IGNORE INTO mistakes_book_v2 
        (id, user_id, mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status, notes)
        SELECT id, 'default', mcq_id, set_name, chapter_code, incorrect_count, last_selected_option, last_attempted_at, revision_status, notes FROM mistakes_book
        """)
        cursor.execute("DROP TABLE mistakes_book")
        cursor.execute("ALTER TABLE mistakes_book_v2 RENAME TO mistakes_book")

    qp_cols = _get_table_columns(cursor, "question_progress")
    if 'user_id' not in qp_cols:
        cursor.execute("""
        CREATE TABLE question_progress_v2 (
            user_id TEXT NOT NULL DEFAULT 'default',
            mcq_id INTEGER NOT NULL,
            set_name TEXT NOT NULL,
            chapter_code TEXT,
            attempt_count INTEGER DEFAULT 0,
            correct_count INTEGER DEFAULT 0,
            incorrect_count INTEGER DEFAULT 0,
            last_result TEXT,
            last_attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, mcq_id),
            FOREIGN KEY (mcq_id) REFERENCES mcqs (id) ON DELETE CASCADE
        )
        """)
        cursor.execute("""
        INSERT OR IGNORE INTO question_progress_v2 
        (user_id, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at)
        SELECT 'default', mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at FROM question_progress
        """)
        cursor.execute("DROP TABLE question_progress")
        cursor.execute("ALTER TABLE question_progress_v2 RENAME TO question_progress")

    # Backfill or synchronize question_progress safely from attempts and mistakes
    _sync_question_progress(conn)

    conn.commit()
    conn.close()

    # Run versioned schema migrations (001_auth, etc.)
    run_migrations()


def _get_table_columns(cursor, table_name):
    """Return a set of column names for a table (works on both SQLite and Postgres)."""
    if config.IS_POSTGRES:
        cursor.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
            (table_name,)
        )
        return {row['column_name'] for row in cursor.fetchall()}
    cursor.execute(f"PRAGMA table_info({table_name})")
    return {row['name'] for row in cursor.fetchall()}


def run_migrations():
    """Idempotent, versioned migration runner tracked via schema_version."""
    conn = get_direct_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        conn.commit()

        cursor.execute("SELECT version FROM schema_version")
        applied = {row[0] if not isinstance(row, dict) else row['version'] for row in cursor.fetchall()}

        if 1 not in applied:
            _apply_001_auth(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (1, '001_auth')")
            conn.commit()

        if 2 not in applied:
            _apply_002_constraints_and_indexes(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (2, '002_constraints_and_indexes')")
            conn.commit()

        if 3 not in applied:
            _apply_003_ux_features(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (3, '003_ux_features')")
            conn.commit()

        if 4 not in applied:
            _apply_004_single_source_truth(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (4, '004_single_source_truth')")
            conn.commit()

        if 5 not in applied:
            _apply_005_flagship_engine(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (5, '005_flagship_engine')")
            conn.commit()

        if 6 not in applied:
            _apply_006_security_and_platform(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (6, '006_security_and_platform')")
            conn.commit()

        if 7 not in applied:
            _apply_007_subject_model(conn)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (7, '007_subject_model')")
            conn.commit()

        if 8 not in applied:
            from app import study_room_repo
            pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
            study_room_repo.ensure_schema(cursor, pk_auto=pk_auto)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (8, '008_study_room')")
            conn.commit()

        if 9 not in applied:
            from app import study_room_repo
            pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
            study_room_repo.ensure_schema(cursor, pk_auto=pk_auto)
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (9, '009_study_events')")
            conn.commit()

        if 10 not in applied:
            _safe_add_column(cursor, "users", "totp_last_used_step INTEGER DEFAULT NULL")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcq_versions_mcq ON mcq_versions(mcq_id)")
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (10, '010_security_hardening')")
            conn.commit()

        if 11 not in applied:
            for col_def in (
                "question_type TEXT DEFAULT ''",
                "cognitive_level INTEGER DEFAULT 0",
                "trap_category TEXT DEFAULT ''",
                "tested_concept TEXT DEFAULT ''",
                "amendment_sensitive INTEGER DEFAULT 0",
                "quality_score_100 INTEGER DEFAULT 0",
            ):
                _safe_add_column(cursor, "mcqs", col_def)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_trap_cat ON mcqs(trap_category)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_qtype ON mcqs(question_type)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_cog_lvl ON mcqs(cognitive_level)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_amend_sens ON mcqs(amendment_sensitive)")
            cursor.execute("INSERT INTO schema_version (version, name) VALUES (11, '011_academic_metadata')")
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _apply_001_auth(conn):
    """Migration 001: Auth, sessions, recovery codes, handle history, rate limits, per-user revisions."""
    cursor = conn.cursor()
    pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"

    # 1. Server-side sessions (256-bit token stored as SHA-256 hash)
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS sessions (
        id {pk_auto},
        token_hash TEXT UNIQUE NOT NULL,
        user_id TEXT NOT NULL,
        csrf_token TEXT NOT NULL,
        ip_address TEXT DEFAULT '',
        user_agent TEXT DEFAULT '',
        remember_me INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        expires_at TIMESTAMP NOT NULL
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_token_hash ON sessions(token_hash)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id)")

    # 2. One-time hashed recovery codes for guest accounts
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS recovery_codes (
        id {pk_auto},
        user_id TEXT NOT NULL,
        code_hash TEXT NOT NULL,
        used_at TIMESTAMP NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recovery_codes_user_id ON recovery_codes(user_id)")

    # 3. Handle change history & cool-down tracking
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS handle_history (
        id {pk_auto},
        user_id TEXT NOT NULL,
        old_handle TEXT NOT NULL,
        old_handle_lower TEXT NOT NULL,
        changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        available_after TIMESTAMP NOT NULL
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_handle_history_lower ON handle_history(old_handle_lower)")

    # 4. Per-IP / per-ID rate limiting counters
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS login_attempts (
        id {pk_auto},
        key TEXT UNIQUE NOT NULL,
        kind TEXT NOT NULL DEFAULT 'login',
        fail_count INTEGER DEFAULT 0,
        locked_until TIMESTAMP NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_login_attempts_key ON login_attempts(key)")

    # 5. Auth & security audit log
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS auth_audit_logs (
        id {pk_auto},
        user_id TEXT,
        event_type TEXT NOT NULL,
        ip_address TEXT DEFAULT '',
        user_agent TEXT DEFAULT '',
        metadata_json TEXT DEFAULT '{{}}',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_auth_audit_user ON auth_audit_logs(user_id)")

    # 6. Per-user topic revision status (replaces global topics.is_revised)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS topic_revisions (
        user_id TEXT NOT NULL,
        topic_id INTEGER NOT NULL,
        is_revised INTEGER DEFAULT 0,
        last_revised_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, topic_id)
    )
    """)
    cursor.execute("""
    INSERT OR IGNORE INTO topic_revisions (user_id, topic_id, is_revised, last_revised_at)
    SELECT 'default', id, is_revised, COALESCE(last_revised_at, CURRENT_TIMESTAMP)
    FROM topics WHERE is_revised = 1
    """)

    # 7. Per-user preferences
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_preferences (
        user_id TEXT PRIMARY KEY,
        preferred_set TEXT DEFAULT 'A',
        theme TEXT DEFAULT 'light',
        exam_date TEXT,
        daily_goal INTEGER DEFAULT 20,
        study_intensity TEXT DEFAULT 'normal',
        onboarding_done INTEGER DEFAULT 0,
        prefs_json TEXT DEFAULT '{}',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 8. Extend users table safely
    u_cols = _get_table_columns(cursor, "users")
    for col_name, col_def in [
        ("handle", "TEXT"),
        ("handle_lower", "TEXT"),
        ("display_name", "TEXT"),
        ("email_verified", "INTEGER DEFAULT 0"),
        ("avatar_url", "TEXT"),
        ("role", "TEXT DEFAULT 'user'"),
        ("is_active", "INTEGER DEFAULT 1"),
        ("legacy_claimed", "INTEGER DEFAULT 0"),
        ("recovery_acknowledged", "INTEGER DEFAULT 0"),
        ("handle_changed_at", "TIMESTAMP"),
    ]:
        if col_name not in u_cols:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_handle_lower ON users(handle_lower) WHERE handle_lower IS NOT NULL")

    # 9. Ownership & visibility on mcqs + research_records
    m_cols = _get_table_columns(cursor, "mcqs")
    if "created_by_user_id" not in m_cols:
        cursor.execute("ALTER TABLE mcqs ADD COLUMN created_by_user_id TEXT DEFAULT NULL")
    if "visibility" not in m_cols:
        cursor.execute("ALTER TABLE mcqs ADD COLUMN visibility TEXT DEFAULT 'global'")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_creator ON mcqs(created_by_user_id)")

    r_cols = _get_table_columns(cursor, "research_records")
    if "created_by_user_id" not in r_cols:
        cursor.execute("ALTER TABLE research_records ADD COLUMN created_by_user_id TEXT DEFAULT NULL")

    # 9b. Phase 5 Subject Model (handled in Migration 007)

    # 10. Ensure flashcard_progress exists and add indexes on user_id across user-owned tables
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS flashcard_progress (
        id {pk_auto},
        user_id TEXT NOT NULL DEFAULT 'default',
        card_key TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'unmastered',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, card_key)
    )
    """)
    for tbl in ["attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress"]:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS idx_{tbl}_user_id ON {tbl}(user_id)")

    conn.commit()


def _apply_002_constraints_and_indexes(conn):
    """Migration 002: Clean bad rows, add idempotency columns, NOT NULL/FK/UNIQUE constraints & perf indexes."""
    cursor = conn.cursor()

    # 1. Remove known bad CLI-test user row if present
    for tbl in ["sessions", "recovery_codes", "handle_history", "auth_audit_logs", "topic_revisions",
                "user_preferences", "attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress"]:
        cursor.execute(f"DELETE FROM {tbl} WHERE user_id = ?", ("StrongPass123!",))
    cursor.execute("DELETE FROM users WHERE user_id = ?", ("StrongPass123!",))

    # 2. Ensure 'default' legacy user row exists so FK constraints succeed
    cursor.execute("""
    INSERT INTO users (user_id, username, handle, handle_lower, auth_type, name, display_name, role, is_active, legacy_claimed)
    VALUES ('default', 'default', NULL, NULL, 'guest', 'Legacy Guest', 'Legacy Guest', 'user', 1, 0)
    ON CONFLICT (user_id) DO NOTHING
    """)

    # 3. Backfill any NULL user_id rows to 'default'
    for tbl in ["attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress", "topic_revisions"]:
        cursor.execute(f"UPDATE {tbl} SET user_id = 'default' WHERE user_id IS NULL OR user_id = ''")

    # 4. Add client_event_id for idempotent attempt submission & practice deduplication table
    a_cols = _get_table_columns(cursor, "attempts")
    if "client_event_id" not in a_cols:
        cursor.execute("ALTER TABLE attempts ADD COLUMN client_event_id TEXT DEFAULT NULL")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_attempts_user_event ON attempts(user_id, client_event_id) WHERE client_event_id IS NOT NULL")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS practice_events (
        user_id TEXT NOT NULL,
        client_event_id TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, client_event_id)
    )
    """)

    # 5. Performance indexes (both SQLite & Postgres)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_set_vis ON mcqs(set_name, visibility)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_set_chap ON mcqs(set_name, chapter_code)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user_set_time ON attempts(user_id, set_name, attempted_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mistakes_user_set_status ON mistakes_book(user_id, set_name, revision_status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_qprog_user_set ON question_progress(user_id, set_name, last_result)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_handle_lower ON users(handle_lower) WHERE handle_lower IS NOT NULL")

    # 6. Postgres-specific NOT NULL & FOREIGN KEY ON DELETE CASCADE constraints
    if config.IS_POSTGRES:
        for tbl in ["attempts", "bookmarks", "mistakes_book"]:
            cursor.execute(f"ALTER TABLE {tbl} ALTER COLUMN user_id SET NOT NULL")

        # Ensure any orphan user_id rows (if any existed in child tables) are quarantined to 'default'
        for tbl in ["sessions", "recovery_codes", "handle_history", "topic_revisions",
                    "user_preferences", "attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress"]:
            cursor.execute(f"DELETE FROM {tbl} WHERE user_id NOT IN (SELECT user_id FROM users)")

        fk_tables = [
            "sessions", "recovery_codes", "handle_history", "topic_revisions",
            "user_preferences", "attempts", "bookmarks", "mistakes_book", "question_progress", "flashcard_progress"
        ]
        for tbl in fk_tables:
            cname = f"fk_{tbl}_user_id"
            cursor.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{cname}') THEN
                    ALTER TABLE {tbl}
                    ADD CONSTRAINT {cname}
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE;
                END IF;
            END $$;
            """)

    conn.commit()


def _sync_question_progress(conn):
    """Safely backfill question_progress from historical attempts and mistakes_book"""
    cursor = conn.cursor()
    cursor.execute("SELECT count(*) FROM question_progress")
    count = cursor.fetchone()[0]
    if count > 0:
        return

    progress = {}
    try:
        cursor.execute("SELECT id, set_name, attempted_at, responses_json FROM attempts ORDER BY id ASC")
        for att in cursor.fetchall():
            resp_str = att['responses_json']
            if not resp_str:
                continue
            try:
                resps = json.loads(resp_str)
                for r in resps:
                    q_id = r.get('id')
                    if not q_id:
                        continue
                    if r.get('is_attempted'):
                        if q_id not in progress:
                            progress[q_id] = {
                                'mcq_id': q_id,
                                'set_name': att['set_name'],
                                'chapter_code': r.get('chapter_code', ''),
                                'attempt_count': 0,
                                'correct_count': 0,
                                'incorrect_count': 0,
                                'last_result': '',
                                'last_attempted_at': att['attempted_at']
                            }
                        p = progress[q_id]
                        p['attempt_count'] += 1
                        if r.get('is_correct'):
                            p['correct_count'] += 1
                            p['last_result'] = 'correct'
                        else:
                            p['incorrect_count'] += 1
                            p['last_result'] = 'incorrect'
                        p['last_attempted_at'] = att['attempted_at']
            except Exception:
                pass
    except Exception:
        pass

    try:
        cursor.execute("SELECT mcq_id, set_name, chapter_code, incorrect_count, last_attempted_at, revision_status FROM mistakes_book")
        for mb in cursor.fetchall():
            m_id = mb['mcq_id']
            rev_status = mb['revision_status']
            inc_cnt = mb['incorrect_count']
            if m_id not in progress:
                progress[m_id] = {
                    'mcq_id': m_id,
                    'set_name': mb['set_name'],
                    'chapter_code': mb['chapter_code'],
                    'attempt_count': inc_cnt,
                    'correct_count': 1 if rev_status == 'Mastered' else 0,
                    'incorrect_count': inc_cnt,
                    'last_result': 'correct' if rev_status == 'Mastered' else 'incorrect',
                    'last_attempted_at': mb['last_attempted_at']
                }
            else:
                p = progress[m_id]
                if inc_cnt > p['incorrect_count']:
                    p['incorrect_count'] = inc_cnt
                if p['attempt_count'] < (p['correct_count'] + p['incorrect_count']):
                    p['attempt_count'] = p['correct_count'] + p['incorrect_count']
                if rev_status == 'Mastered':
                    p['last_result'] = 'correct'
                    if p['correct_count'] == 0:
                        p['correct_count'] = 1
                        p['attempt_count'] += 1
    except Exception:
        pass

    for q_id, p in progress.items():
        cursor.execute("SELECT set_name, chapter_code FROM mcqs WHERE id = ?", (q_id,))
        q_row = cursor.fetchone()
        if q_row:
            cursor.execute("""
            INSERT INTO question_progress
            (user_id, mcq_id, set_name, chapter_code, attempt_count, correct_count, incorrect_count, last_result, last_attempted_at)
            VALUES ('default', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, mcq_id) DO UPDATE SET
                set_name = excluded.set_name,
                chapter_code = excluded.chapter_code,
                attempt_count = excluded.attempt_count,
                correct_count = excluded.correct_count,
                incorrect_count = excluded.incorrect_count,
                last_result = excluded.last_result,
                last_attempted_at = excluded.last_attempted_at
            """, (q_id, q_row['set_name'], q_row['chapter_code'], p['attempt_count'], p['correct_count'], p['incorrect_count'], p['last_result'], p['last_attempted_at']))


def _apply_003_ux_features(conn):
    """Migration 003: Question reports, practice/mock cross-device sessions, spaced repetition & mistake tags."""
    cursor = conn.cursor()
    pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS question_reports (
        id {pk_auto},
        user_id TEXT NOT NULL,
        mcq_id INTEGER NOT NULL,
        reason TEXT NOT NULL,
        details TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open',
        admin_notes TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        resolved_at TIMESTAMP DEFAULT NULL
    )
    """)

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS practice_sessions (
        id {pk_auto},
        user_id TEXT NOT NULL,
        set_name TEXT NOT NULL,
        mode TEXT NOT NULL,
        question_ids_json TEXT NOT NULL,
        responses_json TEXT NOT NULL DEFAULT '{{}}',
        current_index INTEGER NOT NULL DEFAULT 0,
        elapsed_seconds INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS mock_sessions (
        id {pk_auto},
        user_id TEXT NOT NULL,
        set_name TEXT NOT NULL,
        mode TEXT NOT NULL,
        question_ids_json TEXT NOT NULL,
        responses_json TEXT NOT NULL DEFAULT '{{}}',
        statuses_json TEXT NOT NULL DEFAULT '[]',
        current_index INTEGER NOT NULL DEFAULT 0,
        duration_seconds INTEGER NOT NULL DEFAULT 10800,
        tab_switches INTEGER NOT NULL DEFAULT 0,
        started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        status TEXT NOT NULL DEFAULT 'active',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    qp_cols = _get_table_columns(cursor, "question_progress")
    if "consecutive_correct" not in qp_cols:
        cursor.execute("ALTER TABLE question_progress ADD COLUMN consecutive_correct INTEGER DEFAULT 0")
    if "last_confidence" not in qp_cols:
        cursor.execute("ALTER TABLE question_progress ADD COLUMN last_confidence TEXT DEFAULT NULL")
    if "last_time_sec" not in qp_cols:
        cursor.execute("ALTER TABLE question_progress ADD COLUMN last_time_sec INTEGER DEFAULT 0")

    mb_cols = _get_table_columns(cursor, "mistakes_book")
    if "reason_tag" not in mb_cols:
        cursor.execute("ALTER TABLE mistakes_book ADD COLUMN reason_tag TEXT DEFAULT NULL")
    if "consecutive_correct" not in mb_cols:
        cursor.execute("ALTER TABLE mistakes_book ADD COLUMN consecutive_correct INTEGER DEFAULT 0")
    if "archived" not in mb_cols:
        cursor.execute("ALTER TABLE mistakes_book ADD COLUMN archived INTEGER DEFAULT 0")
    if "next_review_at" not in mb_cols:
        cursor.execute("ALTER TABLE mistakes_book ADD COLUMN next_review_at TIMESTAMP DEFAULT NULL")

    m_cols = _get_table_columns(cursor, "mcqs")
    if "rejected_reason" not in m_cols:
        cursor.execute("ALTER TABLE mcqs ADD COLUMN rejected_reason TEXT DEFAULT NULL")

    u_cols = _get_table_columns(cursor, "users")
    if "login_count" not in u_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN login_count INTEGER DEFAULT 0")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_qreports_status ON question_reports(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_psess_user_status ON practice_sessions(user_id, status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_msess_user_status ON mock_sessions(user_id, status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mistakes_archived_due ON mistakes_book(user_id, archived, next_review_at)")
    conn.commit()


def _apply_004_single_source_truth(conn):
    """Migration 004: append-only attempt_events, derived question_state, daily_stats, notifications."""
    cursor = conn.cursor()
    pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS attempt_events (
        id {pk_auto},
        user_id TEXT NOT NULL,
        question_id INTEGER NOT NULL,
        mode TEXT NOT NULL DEFAULT 'practice',
        selected_option TEXT DEFAULT NULL,
        is_correct INTEGER NOT NULL,
        time_taken_sec INTEGER NOT NULL DEFAULT 0,
        confidence TEXT DEFAULT NULL,
        session_id TEXT DEFAULT NULL,
        client_event_id TEXT DEFAULT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ae_user_q ON attempt_events(user_id, question_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ae_user_created ON attempt_events(user_id, created_at)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_ae_user_evt ON attempt_events(user_id, client_event_id) WHERE client_event_id IS NOT NULL")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS question_state (
        user_id TEXT NOT NULL,
        question_id INTEGER NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        correct_streak INTEGER NOT NULL DEFAULT 0,
        last_result TEXT DEFAULT NULL,
        confidence_trend TEXT DEFAULT NULL,
        due_at TIMESTAMP DEFAULT NULL,
        mastery TEXT NOT NULL DEFAULT 'unseen',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, question_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_qs_user_due ON question_state(user_id, due_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_qs_user_mastery ON question_state(user_id, mastery)")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS daily_stats (
        user_id TEXT NOT NULL,
        stat_date TEXT NOT NULL,
        questions_answered INTEGER NOT NULL DEFAULT 0,
        correct_count INTEGER NOT NULL DEFAULT 0,
        mocks_completed INTEGER NOT NULL DEFAULT 0,
        time_spent_sec INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, stat_date)
    )
    """)

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS notifications (
        id {pk_auto},
        user_id TEXT NOT NULL,
        message TEXT NOT NULL,
        is_read INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_mcqs_chapter ON mcqs(chapter_code)")

    # Backfill question_state from existing question_progress without losing legacy data
    cursor.execute("""
    INSERT OR IGNORE INTO question_state (user_id, question_id, attempts, correct_streak, last_result, confidence_trend, due_at, mastery, updated_at)
    SELECT
        qp.user_id,
        qp.mcq_id,
        qp.attempt_count,
        COALESCE(qp.consecutive_correct, CASE WHEN qp.last_result = 'correct' THEN 1 ELSE 0 END),
        qp.last_result,
        qp.last_confidence,
        CURRENT_TIMESTAMP,
        CASE
            WHEN qp.last_result = 'incorrect' THEN 'needs_practice'
            WHEN COALESCE(qp.consecutive_correct, 0) >= 3 AND COALESCE(qp.last_confidence, '') != 'Guess' THEN 'mastered'
            ELSE 'learning'
        END,
        COALESCE(qp.last_attempted_at, CURRENT_TIMESTAMP)
    FROM question_progress qp
    """)
    conn.commit()


def _safe_add_column(cursor, table, column_def):
    """Idempotently add a column on both SQLite and Postgres."""
    col_name = column_def.split()[0]
    try:
        if config.IS_POSTGRES:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column_def}")
        else:
            cursor.execute(f"PRAGMA table_info({table})")
            existing = {r[1] for r in cursor.fetchall()}
            if col_name not in existing:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
    except Exception:
        pass


def _apply_005_flagship_engine(conn):
    """Migration 005: FSRS memory state, MCQ review/amendment metadata, and private user_notes."""
    cursor = conn.cursor()
    pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"

    for col_def in [
        "stability REAL DEFAULT 1.0",
        "difficulty REAL DEFAULT 0.5",
        "retrievability REAL DEFAULT 1.0",
        "last_reviewed_at TIMESTAMP DEFAULT NULL",
    ]:
        _safe_add_column(cursor, "question_state", col_def)

    for col_def in [
        "review_status TEXT DEFAULT 'Reviewed'",
        "verified_at TEXT DEFAULT NULL",
        "amendment_date TEXT DEFAULT NULL",
        "amendment_note TEXT DEFAULT NULL",
    ]:
        _safe_add_column(cursor, "mcqs", col_def)

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS user_notes (
        id {pk_auto},
        user_id TEXT NOT NULL,
        target_type TEXT NOT NULL,
        target_id TEXT NOT NULL,
        title TEXT DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, target_type, target_id)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_notes_uid ON user_notes(user_id, target_type)")


def _apply_006_security_and_platform(conn):
    """Migration 006: RBAC, TOTP, step-up auth, identities, audit log, server scoring, plans."""
    cursor = conn.cursor()
    pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"

    for col_def in [
        "is_internal INTEGER NOT NULL DEFAULT 0",
        "is_suspended INTEGER NOT NULL DEFAULT 0",
        "totp_secret TEXT DEFAULT NULL",
        "totp_enabled INTEGER NOT NULL DEFAULT 0",
        "totp_backup_codes_json TEXT DEFAULT NULL",
        "must_reset_password INTEGER NOT NULL DEFAULT 0",
        "last_step_up_at TIMESTAMP DEFAULT NULL",
        "plan_code TEXT NOT NULL DEFAULT 'free'",
        "preferred_view_mode TEXT DEFAULT NULL",
    ]:
        _safe_add_column(cursor, "users", col_def)

    _safe_add_column(cursor, "sessions", "last_step_up_at TIMESTAMP DEFAULT NULL")
    _safe_add_column(cursor, "mock_sessions", "option_map_json TEXT NOT NULL DEFAULT '{}'")
    _safe_add_column(cursor, "practice_sessions", "option_map_json TEXT NOT NULL DEFAULT '{}'")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS identities (
        id {pk_auto},
        user_id TEXT NOT NULL,
        provider TEXT NOT NULL,
        provider_subject TEXT NOT NULL,
        email TEXT DEFAULT NULL,
        email_verified INTEGER NOT NULL DEFAULT 0,
        is_primary INTEGER NOT NULL DEFAULT 0,
        linked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(provider, provider_subject)
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_identities_user ON identities(user_id)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS account_merges (
        id {pk_auto},
        kept_user_id TEXT NOT NULL,
        merged_user_id TEXT NOT NULL,
        snapshot_json TEXT NOT NULL DEFAULT '{{}}',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        reversible_until TIMESTAMP DEFAULT NULL,
        reverted_at TIMESTAMP DEFAULT NULL
    )
    """)

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS admin_audit_log (
        id {pk_auto},
        actor_user_id TEXT,
        actor_handle TEXT,
        action TEXT NOT NULL,
        target_type TEXT,
        target_id TEXT,
        before_json TEXT,
        after_json TEXT,
        reason TEXT,
        ip TEXT,
        user_agent TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_created ON admin_audit_log(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_actor ON admin_audit_log(actor_user_id, action)")

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS mcq_versions (
        id {pk_auto},
        mcq_id INTEGER NOT NULL,
        edited_by_user_id TEXT,
        reason TEXT,
        snapshot_json TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS system_flags (
        flag_key TEXT PRIMARY KEY,
        flag_value TEXT DEFAULT '',
        updated_by TEXT DEFAULT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS announcements (
        id {pk_auto},
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        target_set TEXT NOT NULL DEFAULT 'ALL',
        active INTEGER NOT NULL DEFAULT 1,
        created_by TEXT DEFAULT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS plans (
        code TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        price_inr INTEGER NOT NULL DEFAULT 0,
        is_active INTEGER NOT NULL DEFAULT 1
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS entitlements (
        plan_code TEXT NOT NULL,
        feature_key TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        limit_value INTEGER DEFAULT NULL,
        PRIMARY KEY (plan_code, feature_key)
    )
    """)

    cursor.execute("""
        INSERT INTO plans (code, name, description, price_inr, is_active)
        VALUES ('free', 'Free Plan', 'Full access to CA Final SPOM practice, mocks, spaced repetition, and handbook.', 0, 1)
        ON CONFLICT (code) DO NOTHING
    """)
    for fkey in ('full_mocks_unlimited', 'advanced_analytics', 'revision_sheets', 'adaptive_plan'):
        cursor.execute("""
            INSERT INTO entitlements (plan_code, feature_key, enabled, limit_value)
            VALUES ('free', ?, 1, NULL)
            ON CONFLICT (plan_code, feature_key) DO NOTHING
        """, (fkey,))

    # Migrate existing password & Google users into identities idempotently
    cursor.execute("SELECT user_id, password_hash, google_sub, email, email_verified FROM users")
    for u in cursor.fetchall():
        if u['password_hash']:
            cursor.execute("""
                INSERT INTO identities (user_id, provider, provider_subject, email, email_verified, is_primary)
                VALUES (?, 'password', ?, ?, ?, 1)
                ON CONFLICT (provider, provider_subject) DO NOTHING
            """, (u['user_id'], u['user_id'], u['email'], int(u['email_verified'] or 0)))
        if u['google_sub']:
            cursor.execute("""
                INSERT INTO identities (user_id, provider, provider_subject, email, email_verified, is_primary)
                VALUES (?, 'google', ?, ?, ?, ?)
                ON CONFLICT (provider, provider_subject) DO NOTHING
            """, (u['user_id'], u['google_sub'], u['email'], int(u['email_verified'] or 0), 0 if u['password_hash'] else 1))


def _apply_007_subject_model(conn):
    """Migration 007: Phase 5 subject-centric syllabus model (exams, subjects, user_subjects + backfill)."""
    pk_auto = "SERIAL PRIMARY KEY" if config.IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    cursor = conn.cursor()
    _apply_subject_model_migration(cursor, pk_auto=pk_auto)
    conn.commit()


def _apply_subject_model_migration(cursor, pk_auto="INTEGER PRIMARY KEY AUTOINCREMENT"):
    """Idempotent creation and backfill of exams, subjects, user_subjects, and FK columns."""
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS exams (
        id {pk_auto},
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL
    )
    """)
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS subjects (
        id {pk_auto},
        exam_id INTEGER NOT NULL REFERENCES exams(id),
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        paper_number INTEGER,
        is_published INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_subjects (
        user_id TEXT NOT NULL,
        subject_id INTEGER NOT NULL REFERENCES subjects(id),
        is_enrolled INTEGER NOT NULL DEFAULT 1,
        notify_on_launch INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, subject_id)
    )
    """)

    for tbl, col, col_def in [
        ("chapters", "subject_id", "INTEGER"),
        ("mcqs", "subject_id", "INTEGER"),
        ("mcqs", "chapter_id", "INTEGER"),
        ("mcqs", "source", "TEXT DEFAULT 'ICAI'"),
        ("mcqs", "attempt", "TEXT"),
        ("attempts", "subject_id", "INTEGER"),
        ("user_preferences", "preferred_subject_id", "INTEGER"),
        ("user_preferences", "target_attempt", "TEXT"),
        ("user_preferences", "daily_goal_questions", "INTEGER DEFAULT 20"),
        ("user_preferences", "daily_goal_minutes", "INTEGER DEFAULT 30"),
    ]:
        cols = _get_table_columns(cursor, tbl)
        if col not in cols:
            cursor.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {col_def}")

    cursor.execute("INSERT INTO exams (code, name) VALUES ('CA_FINAL', 'CA Final') ON CONFLICT (code) DO NOTHING")
    cursor.execute("SELECT id FROM exams WHERE code = 'CA_FINAL'")
    ex_row = cursor.fetchone()
    if ex_row:
        exam_id = ex_row["id"] if isinstance(ex_row, dict) else ex_row[0]
        seed_subjects = [
            ("LAW_SPOM", "Corporate & Economic Laws (SPOM Set A)", 101, 1),
            ("SCPM_SPOM", "Strategic Cost & Performance Management (SPOM Set B)", 102, 1),
            ("FR", "Financial Reporting", 1, 1),
            ("AFM", "Advanced Financial Management", 2, 0),
            ("AUDIT", "Advanced Auditing, Assurance and Professional Ethics", 3, 0),
            ("DT", "Direct Tax Laws & International Taxation", 4, 0),
            ("IDT", "Indirect Tax Laws", 5, 0),
            ("IBS", "Integrated Business Solutions (Multidisciplinary Case Study)", 6, 0),
        ]
        for s_code, s_name, p_num, is_pub in seed_subjects:
            cursor.execute("""
                INSERT INTO subjects (exam_id, code, name, paper_number, is_published)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (code) DO NOTHING
            """, (exam_id, s_code, s_name, p_num, is_pub))

    # Backfill subject_id and chapter_id from legacy set_name / chapter_code
    cursor.execute("""
        UPDATE chapters
        SET subject_id = (
            SELECT id FROM subjects WHERE code = CASE
                WHEN UPPER(chapters.set_name) = 'B' THEN 'SCPM_SPOM'
                WHEN UPPER(chapters.set_name) = 'A' THEN 'LAW_SPOM'
                ELSE UPPER(chapters.set_name)
            END
        )
        WHERE subject_id IS NULL
    """)
    cursor.execute("""
        UPDATE mcqs
        SET subject_id = (
            SELECT id FROM subjects WHERE code = CASE
                WHEN UPPER(mcqs.set_name) = 'B' THEN 'SCPM_SPOM'
                WHEN UPPER(mcqs.set_name) = 'A' THEN 'LAW_SPOM'
                ELSE UPPER(mcqs.set_name)
            END
        )
        WHERE subject_id IS NULL
    """)
    cursor.execute("""
        UPDATE mcqs
        SET chapter_id = (
            SELECT c.id FROM chapters c WHERE c.code = mcqs.chapter_code
        )
        WHERE chapter_id IS NULL
    """)
    cursor.execute("""
        UPDATE attempts
        SET subject_id = (
            SELECT id FROM subjects WHERE code = CASE WHEN UPPER(attempts.set_name) = 'B' THEN 'SCPM_SPOM' ELSE 'LAW_SPOM' END
        )
        WHERE subject_id IS NULL
    """)
    cursor.execute("""
        UPDATE user_preferences
        SET preferred_subject_id = (
            SELECT id FROM subjects WHERE code = CASE WHEN UPPER(COALESCE(user_preferences.preferred_set, 'A')) = 'B' THEN 'SCPM_SPOM' ELSE 'LAW_SPOM' END
        )
        WHERE preferred_subject_id IS NULL
    """)
    if config.IS_POSTGRES:
        cursor.execute("""
            CREATE OR REPLACE VIEW mcq_sets_v AS
            SELECT m.*,
                   CASE s.code WHEN 'SCPM_SPOM' THEN 'B' ELSE 'A' END AS legacy_set
            FROM mcqs m
            LEFT JOIN subjects s ON s.id = m.subject_id
        """)
    else:
        cursor.execute("""
            CREATE VIEW IF NOT EXISTS mcq_sets_v AS
            SELECT m.*,
                   CASE s.code WHEN 'SCPM_SPOM' THEN 'B' ELSE 'A' END AS legacy_set
            FROM mcqs m
            LEFT JOIN subjects s ON s.id = m.subject_id
        """)


