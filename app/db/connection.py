"""Dual SQLite / Neon PostgreSQL connection adapter, pooling, retries, and backups."""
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

def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_FILE = os.path.join(_ROOT_DIR, "spom_portal.db")

def _get_db_file():
    import sys
    facade = sys.modules.get("database")
    if facade is not None and hasattr(facade, "DB_FILE"):
        return facade.DB_FILE
    return DB_FILE

def _get_backup_dir():
    import sys
    facade = sys.modules.get("database")
    if facade is not None and hasattr(facade, "BACKUP_DIR"):
        return facade.BACKUP_DIR
    return BACKUP_DIR
BACKUP_DIR = os.path.join(_ROOT_DIR, "backups")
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
    conn = sqlite3.connect(_get_db_file())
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
    if os.path.exists(_get_db_file()):
        os.makedirs(_get_backup_dir(), exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(_get_backup_dir(), f"spom_portal_backup_{ts}.db")
        shutil.copy2(_get_db_file(), backup_path)
        return backup_path
    return None


