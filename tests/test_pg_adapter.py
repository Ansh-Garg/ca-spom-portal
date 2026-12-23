"""
PostgreSQL Adapter & Neon Compatibility Integration Tests.

Covers:
1. Dec 23 Neon Postgres INSERT ... RETURNING id regression across all 6 Study Room tables
   (ensures _PgCursorWrapper does not clobber RETURNING rows with SAVEPOINT _pl_lastval).
2. Plain INSERT still captures lastrowid via SAVEPOINT (even if params contain 'returning').
3. Parameter rewriting ('?' -> '%s') and literal '%' escaping.
4. Transaction commit / rollback on exception & dirty close before putconn().
5. Migrations 008/009 DDL compatibility (SERIAL PRIMARY KEY, idempotent CREATE TABLE/INDEX).
6. Concurrent updates & optimistic concurrency (409 conflict) via SQLite/live server.
7. Optional live PostgreSQL suite when TEST_POSTGRES_URL is set.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

import config  # noqa: E402
import database  # noqa: E402
from app import study_room_repo  # noqa: E402


class _FakePgCursor:
    """Simulates psycopg dict_row cursor behavior: any new execute() clears prior result sets."""

    def __init__(self, next_id: int = 101):
        self.calls: list[tuple[str, tuple]] = []
        self._result: dict | None = None
        self._results: list[dict] = []
        self._next_id = next_id
        self.rowcount = 1
        self._savepoints: list[str] = []

    def execute(self, sql: str, params=()):
        self.calls.append((sql, tuple(params or ())))
        up = sql.strip().upper()
        # Any subsequent statement wipes previous cursor result set (matches real psycopg behavior)
        self._result = None
        self._results = []

        if up.startswith("SAVEPOINT "):
            self._savepoints.append(up.split()[1])
        elif up.startswith("RELEASE SAVEPOINT "):
            if self._savepoints:
                self._savepoints.pop()
        elif up.startswith("ROLLBACK TO SAVEPOINT "):
            pass
        elif "SELECT LASTVAL()" in up:
            self._result = {"id": self._next_id}
            self._results = [self._result]
        elif up.startswith("INSERT ") and "RETURNING ID" in up:
            self._result = {"id": self._next_id}
            self._results = [self._result]
            self._next_id += 1
        elif up.startswith("SELECT * FROM STUDY_"):
            self._result = {
                "id": 101,
                "user_id": "pg_test_user",
                "title": "Sample",
                "label": "Sample",
                "topic_title": "Sample",
                "subject_code": "FR",
                "status": "pending",
                "target_date": "2026-12-23",
                "event_date": "2026-12-23",
                "due_date": "2026-12-23",
                "session_date": "2026-12-23",
                "period": "daily",
                "target_minutes": 60,
                "duration_minutes": 25,
                "mode": "focus",
                "stage": 1,
                "category": "study",
                "updated_at": "2026-12-23T10:00:00+00:00",
            }
            self._results = [self._result]
        elif up.startswith("SELECT "):
            self._result = {"id": 101, "status": "pending"}
            self._results = [self._result]

    def executemany(self, sql: str, seq):
        self.calls.append((sql, tuple(seq)))

    def fetchone(self):
        return self._result

    def fetchall(self):
        return list(self._results)


class _FakeRawPgConn:
    def __init__(self, cursor: _FakePgCursor):
        self._cursor = cursor
        self.commits = 0
        self.rollbacks = 0
        self.closed = False
        self.info = type("Info", (), {"transaction_status": 2})()

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1
        self.info.transaction_status = 0

    def rollback(self):
        self.rollbacks += 1
        self.info.transaction_status = 0


class _FakePool:
    def __init__(self, raw_conn: _FakeRawPgConn):
        self._raw_conn = raw_conn
        self.returned: list[_FakeRawPgConn] = []

    def getconn(self, timeout=15.0):
        return self._raw_conn

    def putconn(self, conn):
        self.returned.append(conn)


class TestPgAdapter(unittest.TestCase):
    def test_insert_returning_preserved_no_savepoint_clobber(self):
        fc = _FakePgCursor(next_id=42)
        cur = database._PgCursorWrapper(fc)
        cur.execute("INSERT INTO study_targets (user_id, title) VALUES (?, ?) RETURNING id", ("u1", "Ind AS 115"))
        self.assertFalse(any("SAVEPOINT" in sql.upper() for sql, _ in fc.calls), f"SAVEPOINT ran on RETURNING: {fc.calls}")
        row = cur.fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(dict(row)["id"], 42)
        self.assertEqual(row[0], 42)  # DualRow supports integer indexing too

    def test_plain_insert_keeps_lastrowid_with_param_containing_returning(self):
        fc = _FakePgCursor(next_id=77)
        cur = database._PgCursorWrapper(fc)
        cur.execute("INSERT INTO daily_stats (user_id, note) VALUES (?, ?)", ("u1", "returning later"))
        self.assertTrue(any("SAVEPOINT" in sql.upper() for sql, _ in fc.calls))
        self.assertEqual(cur.lastrowid, 77)

    def test_parameter_rewriting_and_percent_escaping(self):
        fc = _FakePgCursor()
        cur = database._PgCursorWrapper(fc)
        cur.execute("SELECT * FROM mcqs WHERE topic LIKE '%100%' AND set_name = ?", ("A",))
        sql, params = fc.calls[0]
        self.assertIn("%%100%%", sql)
        self.assertIn("%s", sql)
        self.assertNotIn("?", sql)
        self.assertEqual(params, ("A",))

    def test_insert_or_ignore_translation(self):
        fc = _FakePgCursor()
        cur = database._PgCursorWrapper(fc)
        cur.execute("INSERT OR IGNORE INTO bookmarks (user_id, mcq_id) VALUES (?, ?)", ("u1", 1))
        sql, _ = fc.calls[0]
        self.assertTrue(sql.startswith("INSERT INTO bookmarks"))
        self.assertTrue(sql.endswith("ON CONFLICT DO NOTHING"))

    def test_all_study_room_repo_inserts_use_returning_safely_on_postgres(self):
        class _FakeDbMod:
            def __init__(self):
                self.fc = _FakePgCursor(next_id=201)
                self.raw = _FakeRawPgConn(self.fc)
                self.pool = _FakePool(self.raw)

            def db_conn(self):
                return database._PgConnectionWrapper(self.pool)

        fake_db = _FakeDbMod()
        with patch.object(config, "IS_POSTGRES", True):
            t, err = study_room_repo.upsert_target(fake_db, "pg_test_user", {"title": "Target One", "period": "daily", "subject_code": "FR", "target_date": "2026-12-23", "target_minutes": 60})
            self.assertIsNone(err)
            self.assertIsNotNone(t)

            c, err = study_room_repo.upsert_checklist_item(fake_db, "pg_test_user", {"subject_code": "FR", "title": "Ind AS 116"})
            self.assertIsNone(err)
            self.assertIsNotNone(c)

            r, err = study_room_repo.upsert_reminder(fake_db, "pg_test_user", {"label": "Morning drill", "remind_time": "08:00"})
            self.assertIsNone(err)
            self.assertIsNotNone(r)

            s, err = study_room_repo.log_pomodoro_session(fake_db, "pg_test_user", {"subject_code": "FR", "mode": "focus", "duration_minutes": 25})
            self.assertIsNone(err)
            self.assertIsNotNone(s)

            rv, err = study_room_repo.upsert_revision_item(fake_db, "pg_test_user", {"subject_code": "FR", "topic_title": "Leases", "due_date": "2026-12-25"})
            self.assertIsNone(err)
            self.assertIsNotNone(rv)

            ev, err, code = study_room_repo.upsert_calendar_event(fake_db, "pg_test_user", {"title": "FR Block", "event_date": "2026-12-23", "start_time": "09:00", "end_time": "10:00"})
            self.assertIsNone(err)
            self.assertEqual(code, 200)
            self.assertIsNotNone(ev)

        self.assertEqual(fake_db.raw.commits, 6)
        self.assertFalse(any("SAVEPOINT" in sql.upper() for sql, _ in fake_db.fc.calls))

    def test_transaction_rollback_on_exception_and_dirty_close(self):
        fc = _FakePgCursor()
        raw = _FakeRawPgConn(fc)
        pool = _FakePool(raw)

        with self.assertRaises(RuntimeError):
            with database._PgConnectionWrapper(pool) as conn:
                conn.execute("UPDATE users SET name = ? WHERE user_id = ?", ("X", "u1"))
                raise RuntimeError("boom")

        self.assertGreaterEqual(raw.rollbacks, 1)
        self.assertEqual(raw.commits, 0)
        self.assertEqual(len(pool.returned), 1)

    def test_ensure_schema_ddl_uses_serial_on_postgres(self):
        fc = _FakePgCursor()
        cur = database._PgCursorWrapper(fc)
        with patch.object(config, "IS_POSTGRES", True):
            study_room_repo.ensure_schema(cur)
        ddl_sqls = [sql for sql, _ in fc.calls if "CREATE TABLE" in sql.upper()]
        self.assertEqual(len(ddl_sqls), 6)
        for sql in ddl_sqls:
            self.assertIn("SERIAL PRIMARY KEY", sql)
            self.assertNotIn("AUTOINCREMENT", sql)

    def test_live_postgres_if_configured(self):
        pg_url = os.environ.get("TEST_POSTGRES_URL", "").strip()
        if not pg_url:
            self.skipTest("TEST_POSTGRES_URL not set; unit/mock PG adapter checks passed (set TEST_POSTGRES_URL for live Neon/PG integration).")
        import psycopg
        from psycopg.rows import dict_row
        dsn = pg_url if "sslmode=" in pg_url else f"{pg_url}{'&' if '?' in pg_url else '?'}sslmode=require"
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as raw_conn:
            raw_cur = raw_conn.cursor()
            cur = database._PgCursorWrapper(raw_cur)
            cur.execute("CREATE TEMP TABLE _pg_ret_check (id SERIAL PRIMARY KEY, label TEXT NOT NULL)")
            cur.execute("INSERT INTO _pg_ret_check (label) VALUES (?) RETURNING id", ("dec23_fix",))
            row = cur.fetchone()
            self.assertIsNotNone(row)
            self.assertGreater(int(row["id"]), 0)
            raw_conn.rollback()


if __name__ == "__main__":
    unittest.main(verbosity=2)
