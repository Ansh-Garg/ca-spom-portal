"""
Database layer for CA Final SPOM Intelligence-Driven Portal
Features:
- Safe, non-destructive schema migrations
- Exam Intelligence Centre & Topic Priority Scoring (0-100)
- Master Question Bank with verification & provenance tracking
- My Mistakes Book with spaced revision status
- Research Records & Ingestion Logging
- Syllabus & Amendment Control
- Important Topics & Quick Revision Handbook
"""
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


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)

import config
from app.observability import metrics
from app.domain.mastery import compute_mastery as _domain_compute_mastery
from app.domain.handles import validate_handle as _domain_validate_handle
from app.domain.names import validate_display_name as _domain_validate_display_name
from app.domain.memory import update_memory_state as _domain_update_memory_state
from app.domain.diagnosis import diagnose_weak_cause as _domain_diagnose_weak_cause, rank_needle_movers as _domain_rank_needle_movers
from app.domain.item_analysis import analyze_question_item as _domain_analyze_question_item
from app.domain.readiness import compute_heatmap_mode as _domain_compute_heatmap_mode

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spom_portal.db")
BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups")

_pg_pool = None
_pg_pool_lock = threading.Lock()


class _DualRow(dict):
    """Row dict that also supports integer indexing (row[0]) like sqlite3.Row."""
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class _PgCursorWrapper:
    """Thin cursor wrapper so sqlite3-style '?' queries & DDL work seamlessly on Neon Postgres."""
    def __init__(self, cur):
        self._cur = cur
        self._last_id = None

    def execute(self, sql, params=()):
        pg_sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        if "INSERT OR IGNORE INTO" in pg_sql:
            pg_sql = pg_sql.replace("INSERT OR IGNORE INTO", "INSERT INTO", 1) + " ON CONFLICT DO NOTHING"
        elif "INSERT OR REPLACE INTO" in pg_sql:
            # Prefer explicit ON CONFLICT (...) DO UPDATE at call sites; this fallback avoids syntax errors for legacy SQL.
            pg_sql = pg_sql.replace("INSERT OR REPLACE INTO", "INSERT INTO", 1) + " ON CONFLICT DO NOTHING"
        if params:
            pg_sql = re.sub(r'%(?!s)', '%%', pg_sql.replace("?", "%s"))
            t0 = time.perf_counter()
            self._cur.execute(pg_sql, params)
            metrics.record_db_query(pg_sql, (time.perf_counter() - t0) * 1000.0)
        else:
            t0 = time.perf_counter()
            self._cur.execute(pg_sql)
            metrics.record_db_query(pg_sql, (time.perf_counter() - t0) * 1000.0)
        self._last_id = None
        upper_sql = pg_sql.upper()
        has_returning = bool(re.search(r"\bRETURNING\b", upper_sql))
        if pg_sql.lstrip().upper().startswith("INSERT ") and "ON CONFLICT" not in upper_sql and not has_returning:
            try:
                self._cur.execute("SAVEPOINT _pl_lastval")
                self._cur.execute("SELECT LASTVAL() AS id")
                row = self._cur.fetchone()
                if row:
                    self._last_id = row["id"] if isinstance(row, dict) else row[0]
                self._cur.execute("RELEASE SAVEPOINT _pl_lastval")
            except Exception:
                try:
                    self._cur.execute("ROLLBACK TO SAVEPOINT _pl_lastval")
                    self._cur.execute("RELEASE SAVEPOINT _pl_lastval")
                except Exception:
                    pass
        return self

    def executemany(self, sql, seq_of_params):
        pg_sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        if "INSERT OR IGNORE INTO" in pg_sql:
            pg_sql = pg_sql.replace("INSERT OR IGNORE INTO", "INSERT INTO", 1) + " ON CONFLICT DO NOTHING"
        elif "INSERT OR REPLACE INTO" in pg_sql:
            # Prefer explicit ON CONFLICT (...) DO UPDATE at call sites; this fallback avoids syntax errors for legacy SQL.
            pg_sql = pg_sql.replace("INSERT OR REPLACE INTO", "INSERT INTO", 1) + " ON CONFLICT DO NOTHING"
        pg_sql = re.sub(r'%(?!s)', '%%', pg_sql.replace("?", "%s"))
        self._cur.executemany(pg_sql, seq_of_params)
        return self

    def fetchone(self):
        row = self._cur.fetchone()
        return _DualRow(row) if isinstance(row, dict) else row

    def fetchall(self):
        return [_DualRow(r) if isinstance(r, dict) else r for r in self._cur.fetchall()]

    def fetchmany(self, size=200):
        return [_DualRow(r) if isinstance(r, dict) else r for r in self._cur.fetchmany(size)]

    @property
    def lastrowid(self):
        return self._last_id

    @property
    def rowcount(self):
        return self._cur.rowcount


class _PgConnectionWrapper:
    def __init__(self, pool):
        self._pool = pool
        self._conn = None   # set before any call that might raise
        # Always pass a timeout so getconn() never blocks indefinitely.
        self._conn = pool.getconn(timeout=15.0)

    def cursor(self):
        return _PgCursorWrapper(self._conn.cursor())

    def execute(self, sql, params=()):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if self._conn is not None:
            conn = self._conn
            self._conn = None
            try:
                if not conn.closed and conn.info.transaction_status:
                    conn.rollback()
            except Exception:
                pass
            try:
                self._pool.putconn(conn)
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            try:
                self.rollback()
            except Exception:
                pass
        self.close()
        return False

    def __del__(self):
        self.close()


def _get_pg_pool():
    global _pg_pool
    if _pg_pool is None:
        with _pg_pool_lock:
            if _pg_pool is None:
                from psycopg_pool import ConnectionPool
                from psycopg.rows import dict_row
                dsn = config.DATABASE_URL
                if "sslmode=" not in dsn:
                    sep = "&" if "?" in dsn else "?"
                    dsn = f"{dsn}{sep}sslmode=require"
                pool = ConnectionPool(
                    conninfo=dsn,
                    min_size=1,
                    max_size=20,
                    open=True,          # open eagerly so connections exist before first request
                    timeout=15.0,       # getconn() max wait
                    max_idle=120.0,     # return idle conns after 2 min
                    max_lifetime=600.0, # recycle conns every 10 min
                    reconnect_timeout=30.0,
                    check=ConnectionPool.check_connection,
                    kwargs={
                        "row_factory": dict_row,
                        "connect_timeout": 10,
                    },
                )
                # Block until the pool has at least one live connection.
                # Prevents the first request from racing against pool startup.
                try:
                    pool.wait(timeout=15.0)
                except Exception as e:
                    print(f"[pool] wait() warning: {e} — continuing anyway")
                _pg_pool = pool
    return _pg_pool


def _reset_pg_pool():
    """Clear cached pool so next call to _get_pg_pool() creates a fresh one."""
    global _pg_pool
    with _pg_pool_lock:
        old = _pg_pool
        _pg_pool = None
        if old is not None:
            try:
                old.close()
            except Exception:
                pass


class _PgDirectConnectionWrapper:
    """Direct (non-pooled) connection wrapper for DDL/migrations."""
    def __init__(self, raw_conn):
        self._conn = raw_conn

    def cursor(self):
        return _PgCursorWrapper(self._conn.cursor())

    def execute(self, sql, params=()):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None


def get_direct_db_connection():
    """Use DIRECT_DATABASE_URL for migrations/DDL when configured; otherwise use standard connection."""
    if config.IS_POSTGRES and config.DIRECT_DATABASE_URL and config.DIRECT_DATABASE_URL != config.DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        dsn = config.DIRECT_DATABASE_URL
        if "sslmode=" not in dsn:
            sep = "&" if "?" in dsn else "?"
            dsn = f"{dsn}{sep}sslmode=require"
        raw = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=15)
        return _PgDirectConnectionWrapper(raw)
    return get_db_connection()


def run_with_retry(fn, max_retries=2):
    """Retry transient Postgres wake-up / dropped-connection errors with short exponential backoff."""
    delay = 0.25
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as e:
            msg = str(e).lower()
            is_transient = any(k in msg for k in (
                "connection", "closed", "timeout", "pool", "ssl", "eof", "reset by peer", "broken pipe"
            ))
            if not is_transient or attempt >= max_retries:
                raise
            if config.IS_POSTGRES:
                _reset_pg_pool()
            time.sleep(delay)
            delay *= 3


def get_db_connection():
    if config.IS_POSTGRES:
        try:
            return _PgConnectionWrapper(_get_pg_pool())
        except Exception as first_err:
            # Pool may have gone stale (PoolClosed, all conns bad, etc.).
            # Reset and retry once with a fresh pool.
            print(f"[db] pool error ({first_err}), resetting pool and retrying…")
            _reset_pg_pool()
            return _PgConnectionWrapper(_get_pg_pool())
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db_conn():
    """Context manager yielding a DB connection and ensuring close()."""
    conn = get_db_connection()
    try:
        yield conn
    finally:
        conn.close()

def backup_database():
    """Create timestamped backup before migrations"""
    if os.path.exists(DB_FILE):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(BACKUP_DIR, f"spom_portal_backup_{ts}.db")
        shutil.copy2(DB_FILE, backup_path)
        return backup_path
    return None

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


# =========================================================================
# PHASE 2: SERVER-SIDE SESSIONS, RATE LIMITING & AUTH AUDIT LOGS
# =========================================================================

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

# =========================================================================
# CHAPTERS & TOPICS INTELLIGENCE CRUD
# =========================================================================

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

# =========================================================================
# MASTER QUESTION BANK CRUD & QUALITY CONTROL
# =========================================================================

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

# =========================================================================
# BOOKMARKS & MY MISTAKES BOOK
# =========================================================================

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


# =========================================================================
# REVISION HANDBOOK & CONTENT
# =========================================================================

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


# =========================================================================
# RESEARCH RECORDS & INGESTION
# =========================================================================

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

# =========================================================================
# ATTEMPTS & ANALYTICS
# =========================================================================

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

def get_practice_questions(set_name='A', mode='mixed', chapter_code=None, count=10, cohort=None, user_id='default'):
    """
    Supports 10 Exam Practice Modes + Cohort Coverage Modes for specific user:
    - cohort in ('never_attempted', 'wrong_many_times', 'correct_many_times', 'attempted')
    1. important: Questions from top high-priority topics
    2. icai: Official ICAI BoS Module, TYK, and Case Booklet
    3. student_recall: Offline SPOM Exam Recalls
    4. faculty_picked: Faculty recommended
    5. chapter: Single chapter selection
    6. mixed: Multi-chapter random
    7. weak_area: Questions from chapters where user has mistakes
    8. rapid_blitz: Fast-paced review
    9. case_scenarios: Case study questions
    10. adaptive: Blended review based on difficulty & mistake history
    """
    user_id = (user_id or 'default').strip()
    active_cohort = cohort or (mode if mode in ('never_attempted', 'wrong_many_times', 'correct_many_times', 'attempted') else None)
    if active_cohort:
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
    if len(rows) < count:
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


# =========================================================================
# USER ACCOUNTS, GOOGLE SIGN-IN, PASSWORDS & UNIQUE USERNAMES
# =========================================================================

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



# =========================================================================
# REVISION FLASHCARDS & STUDY INTELLIGENCE
# =========================================================================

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


# =========================================================================
# PHASE 5 / 7 / 9: SESSIONS, LEGACY CLAIM, EXPORT, DELETE & ADMIN
# =========================================================================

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
    return {
        "set_a_mcqs": counts.get("A", 0),
        "set_b_mcqs": counts.get("B", 0),
        "total_mcqs": counts.get("A", 0) + counts.get("B", 0),
        "set_a_chapters": ch_counts.get("A", 0),
        "set_b_chapters": ch_counts.get("B", 0),
        "total_learners": total_learners,
        "total_mocks": total_mocks,
    }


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


# =========================================================================
# SECTION 1 & 2: SINGLE SOURCE OF TRUTH (attempt_events, question_state, daily_stats)
# =========================================================================

def compute_mastery(correct_streak, last_result, last_confidence=None):
    """Single canonical definition of mastery: >= 3 consecutive correct with no 'Guess'."""
    return _domain_compute_mastery(correct_streak, last_result, last_confidence)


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
        if not m or (m['set_name'] or '').upper() != set_name:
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


# =============================================================================
# Section 2, 3, 6, 8: Step-up Auth, TOTP, Audit, Identities, Merge, Plans
# =============================================================================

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


# =========================================================================
# PHASE 5: SUBJECT-CENTRIC SYLLABUS MODEL & MIGRATION HELPERS
# =========================================================================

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
        str(DB_FILE if not config.IS_POSTGRES else ""),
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
                   (SELECT COUNT(*) FROM mcqs m WHERE m.subject_id = s.id AND (m.visibility = 'global' OR m.visibility IS NULL)) AS mcq_count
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
                   COUNT(DISTINCT CASE WHEN qs.mastery_state = 'mastered' THEN m.id END) AS mastered_mcqs,
                   COUNT(DISTINCT CASE WHEN qs.total_attempts > 0 THEN m.id END) AS attempted_mcqs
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






